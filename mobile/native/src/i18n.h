#ifndef OCTO_I18N_H
#define OCTO_I18N_H

#include <QObject>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

class I18n : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString language READ language WRITE setLanguage NOTIFY languageChanged)
    Q_PROPERTY(QString effectiveLanguage READ effectiveLanguage NOTIFY languageChanged)
    Q_PROPERTY(QVariantList availableLanguages READ availableLanguages NOTIFY languageChanged)
    Q_PROPERTY(int revision READ revision NOTIFY languageChanged)

public:
    explicit I18n(const QString &org = QString("OctoLab"),
                  const QString &app = QString("BB10App"),
                  QObject *parent = 0);

    bool loadFromDirectory(const QString &dirPath);
    QString language() const;
    QString effectiveLanguage() const;
    Q_INVOKABLE void setLanguage(const QString &code);
    QVariantList availableLanguages() const;
    int revision() const;

    QString format(const QString &key, const QStringList &args = QStringList()) const;

    Q_INVOKABLE QString tr(const QString &key) const;
    Q_INVOKABLE QString tr1(const QString &key, const QString &a0) const;
    Q_INVOKABLE QString tr2(const QString &key, const QString &a0, const QString &a1) const;
    Q_INVOKABLE QString tr3(const QString &key, const QString &a0, const QString &a1, const QString &a2) const;
    Q_INVOKABLE QString meta(const QString &key, const QString &fallback = QString()) const;
    Q_INVOKABLE bool hasKey(const QString &key) const;

    static QString normalizeTag(const QString &tag);
    static QString resolveTag(const QString &tag, const QStringList &availableCodes);
    static QString substitutePlaceholders(const QString &tmpl, const QStringList &args);

signals:
    void languageChanged();

private:
    void discoverPacks();
    void updateEffectiveLanguage();

    QString m_org;
    QString m_app;
    QString m_preference;
    QString m_effective;
    int m_revision;
    QMap<QString, QVariantMap> m_packs;
    QStringList m_orderedCodes;
};

#endif
