#pragma once
#include <QObject>
#include <QVariantMap>
#include <QSqlDatabase>

class Heads : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantList profiles READ profiles NOTIFY changed)
    Q_PROPERTY(int active READ active NOTIFY changed)
    Q_PROPERTY(QString error READ error NOTIFY changed)
public:
    explicit Heads(const QString &path);
    QVariantList profiles() const { return items; }
    int active() const { return current; }
    QString error() const { return problem; }
    Q_INVOKABLE bool save(int index, QVariantMap profile);
    Q_INVOKABLE bool select(int index);
    Q_INVOKABLE bool remove(int index);
    Q_INVOKABLE void importFile();
    Q_INVOKABLE void exportFile();
    Q_INVOKABLE QVariantMap calculate(double height, double offset) const;
signals:
    void changed();
private:
    bool commit(const QVariantList &list, int index);
    bool fail(const QString &message);
    QSqlDatabase db;
    QVariantList items;
    int current = -1;
    QString problem;
    int revision = 0;
};
