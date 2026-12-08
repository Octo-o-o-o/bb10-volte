#include "i18n.h"

#include <bb/data/JsonDataAccess>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QLocale>
#include <QSettings>

I18n::I18n(const QString &org, const QString &app, QObject *parent)
    : QObject(parent),
      m_org(org),
      m_app(app),
      m_preference("auto"),
      m_effective("en"),
      m_revision(0)
{
    discoverPacks();
    QSettings settings(m_org, m_app);
    const QString saved = settings.value("i18n/language", "auto").toString().trimmed();
    if (!saved.isEmpty()) {
        m_preference = (saved == "auto") ? QString("auto") : normalizeTag(saved);
    }
    updateEffectiveLanguage();
}

QString I18n::normalizeTag(const QString &tag)
{
    QString s = tag.trimmed();
    int idx = s.indexOf(':');
    if (idx >= 0) s = s.left(idx);
    idx = s.indexOf('.');
    if (idx >= 0) s = s.left(idx);
    idx = s.indexOf('@');
    if (idx >= 0) s = s.left(idx);
    s.replace('_', '-');
    return s.toLower().trimmed();
}

QString I18n::resolveTag(const QString &tag, const QStringList &availableCodes)
{
    const QString norm = normalizeTag(tag);
    if (norm.isEmpty() || norm == "c" || norm == "posix" || norm == "und" || norm == "unknown") {
        return availableCodes.contains("en") ? QString("en")
             : (availableCodes.isEmpty() ? QString("en") : availableCodes.first());
    }
    if (availableCodes.contains(norm)) {
        return norm;
    }
    if (norm == "zh-hant" || norm == "zh-tw" || norm == "zh-hk" || norm == "zh-mo") {
        if (availableCodes.contains("zh-hant")) return QString("zh-hant");
        if (availableCodes.contains("zh")) return QString("zh");
    }
    const int dash = norm.indexOf('-');
    const QString primary = (dash > 0) ? norm.left(dash) : norm;
    if (primary == "zh" || primary == "zho" || primary == "chi" || primary == "cmn" || primary == "yue") {
        if (availableCodes.contains("zh")) return QString("zh");
        return availableCodes.contains("en") ? QString("en") : QString("en");
    }
    if (availableCodes.contains(primary)) {
        return primary;
    }
    if (availableCodes.contains("en")) {
        return QString("en");
    }
    return availableCodes.isEmpty() ? QString("en") : availableCodes.first();
}

void I18n::discoverPacks()
{
    QStringList candidates;
    candidates << QString("app/native/assets/i18n");
    const QString appDir = QCoreApplication::applicationDirPath();
    if (!appDir.isEmpty()) {
        candidates << (appDir + "/assets/i18n");
    }
    for (int i = 0; i < candidates.size(); ++i) {
        if (loadFromDirectory(candidates.at(i))) {
            return;
        }
    }
}

bool I18n::loadFromDirectory(const QString &dirPath)
{
    QDir dir(dirPath);
    if (!dir.exists()) {
        return false;
    }
    QStringList filters;
    filters << "*.json";
    const QStringList files = dir.entryList(filters, QDir::Files | QDir::Readable, QDir::Name);
    if (files.isEmpty()) {
        return false;
    }

    QMap<QString, QVariantMap> loaded;
    for (int i = 0; i < files.size(); ++i) {
        QFile file(dir.filePath(files.at(i)));
        if (!file.open(QIODevice::ReadOnly)) {
            continue;
        }
        const QByteArray raw = file.readAll();
        bb::data::JsonDataAccess jda;
        const QVariant parsed = jda.loadFromBuffer(raw);
        if (jda.hasError() || parsed.type() != QVariant::Map) {
            continue;
        }
        const QVariantMap pack = parsed.toMap();
        const QVariantMap metaMap = pack.value("_meta").toMap();
        QString code = normalizeTag(metaMap.value("code").toString());
        if (code.isEmpty()) {
            code = normalizeTag(QFileInfo(files.at(i)).completeBaseName());
        }
        if (code.isEmpty()) {
            continue;
        }
        loaded.insert(code, pack);
    }
    if (loaded.isEmpty()) {
        return false;
    }

    m_packs = loaded;
    m_orderedCodes.clear();
    if (m_packs.contains("en")) m_orderedCodes << "en";
    if (m_packs.contains("zh")) m_orderedCodes << "zh";
    QStringList rest = m_packs.keys();
    rest.sort();
    for (int i = 0; i < rest.size(); ++i) {
        const QString c = rest.at(i);
        if (c != "en" && c != "zh") {
            m_orderedCodes << c;
        }
    }
    updateEffectiveLanguage();
    return true;
}

void I18n::updateEffectiveLanguage()
{
    if (m_preference == "auto" || m_preference.isEmpty()) {
        QString sys = QLocale::system().name();
        const QString normSys = normalizeTag(sys);
        if (normSys.isEmpty() || normSys == "c" || normSys == "posix") {
            QFile pps("/pps/services/locale/settings");
            if (pps.open(QIODevice::ReadOnly)) {
                const QByteArray raw = pps.read(4096);
                const QList<QByteArray> lines = raw.split('\n');
                for (int i = 0; i < lines.size(); ++i) {
                    const QString line = QString::fromUtf8(lines.at(i));
                    const int sep = line.indexOf("::");
                    if (sep <= 0) continue;
                    const QString key = line.left(sep).trimmed().toLower();
                    if (key == "language" || key == "locale") {
                        const QString val = line.mid(sep + 2).trimmed();
                        if (!val.isEmpty()) {
                            sys = val;
                            break;
                        }
                    }
                }
            }
        }
        m_effective = resolveTag(sys, m_orderedCodes);
    } else if (m_packs.contains(m_preference)) {
        m_effective = m_preference;
    } else {
        m_effective = resolveTag(m_preference, m_orderedCodes);
    }
}

QString I18n::language() const
{
    return m_preference;
}

QString I18n::effectiveLanguage() const
{
    return m_effective;
}

void I18n::setLanguage(const QString &code)
{
    const QString cleaned = code.trimmed();
    const QString next = (cleaned.isEmpty() || cleaned == "auto")
        ? QString("auto")
        : resolveTag(cleaned, m_orderedCodes);
    if (next == m_preference) {
        return;
    }
    m_preference = next;
    updateEffectiveLanguage();
    QSettings settings(m_org, m_app);
    settings.setValue("i18n/language", m_preference);
    settings.sync();
    ++m_revision;
    emit languageChanged();
}

QVariantList I18n::availableLanguages() const
{
    QVariantList list;
    QVariantMap autoItem;
    autoItem.insert("code", QString("auto"));
    QString autoLabel = hasKey("lang_auto") ? tr("lang_auto")
                      : (hasKey("language_auto") ? tr("language_auto") : QString("Follow System"));
    if (autoLabel.isEmpty()) {
        autoLabel = QString("Follow System");
    }
    autoItem.insert("name", autoLabel);
    list.append(autoItem);

    for (int i = 0; i < m_orderedCodes.size(); ++i) {
        const QString code = m_orderedCodes.at(i);
        const QVariantMap pack = m_packs.value(code);
        const QVariantMap metaMap = pack.value("_meta").toMap();
        QString nativeName = metaMap.value("native_name").toString().trimmed();
        if (nativeName.isEmpty()) {
            nativeName = metaMap.value("name").toString().trimmed();
        }
        if (nativeName.isEmpty()) {
            nativeName = code;
        }
        QVariantMap item;
        item.insert("code", code);
        item.insert("name", nativeName);
        list.append(item);
    }
    return list;
}

int I18n::revision() const
{
    return m_revision;
}

QString I18n::substitutePlaceholders(const QString &tmpl, const QStringList &args)
{
    QString out;
    out.reserve(tmpl.length() + 32);
    const int n = tmpl.length();
    int i = 0;
    while (i < n) {
        const QChar ch = tmpl.at(i);
        if (ch == '{') {
            int j = i + 1;
            int idx = 0;
            bool hasDigit = false;
            while (j < n && tmpl.at(j).isDigit()) {
                hasDigit = true;
                idx = idx * 10 + (tmpl.at(j).unicode() - '0');
                ++j;
            }
            if (hasDigit && j < n && tmpl.at(j) == '}' && idx >= 0 && idx < args.size()) {
                out.append(args.at(idx));
                i = j + 1;
                continue;
            }
        }
        out.append(ch);
        ++i;
    }
    return out;
}

QString I18n::format(const QString &key, const QStringList &args) const
{
    QString val;
    if (m_packs.contains(m_effective)) {
        val = m_packs.value(m_effective).value("strings").toMap().value(key).toString();
    }
    if (val.isEmpty() && m_packs.contains("en")) {
        val = m_packs.value("en").value("strings").toMap().value(key).toString();
    }
    if (val.isEmpty()) {
        return key;
    }
    if (args.isEmpty()) {
        return val;
    }
    return substitutePlaceholders(val, args);
}

QString I18n::tr(const QString &key) const
{
    return format(key);
}

QString I18n::tr1(const QString &key, const QString &a0) const
{
    QStringList args;
    args << a0;
    return format(key, args);
}

QString I18n::tr2(const QString &key, const QString &a0, const QString &a1) const
{
    QStringList args;
    args << a0 << a1;
    return format(key, args);
}

QString I18n::tr3(const QString &key, const QString &a0, const QString &a1, const QString &a2) const
{
    QStringList args;
    args << a0 << a1 << a2;
    return format(key, args);
}

QString I18n::meta(const QString &key, const QString &fallback) const
{
    if (m_packs.contains(m_effective)) {
        const QString val = m_packs.value(m_effective).value("_meta").toMap().value(key).toString();
        if (!val.isEmpty()) return val;
    }
    if (m_packs.contains("en")) {
        const QString val = m_packs.value("en").value("_meta").toMap().value(key).toString();
        if (!val.isEmpty()) return val;
    }
    return fallback;
}

bool I18n::hasKey(const QString &key) const
{
    if (m_packs.contains(m_effective) &&
        !m_packs.value(m_effective).value("strings").toMap().value(key).toString().isEmpty()) {
        return true;
    }
    return m_packs.contains("en") &&
        !m_packs.value("en").value("strings").toMap().value(key).toString().isEmpty();
}
