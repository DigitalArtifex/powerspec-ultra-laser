#pragma once
#include "toolpath.h"
#include <QFutureWatcher>
#include <QQuickPaintedItem>

class Preview : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QVariantMap audit READ audit NOTIFY changed)
    Q_PROPERTY(QString name MEMBER name NOTIFY changed)
    Q_PROPERTY(QString summary MEMBER summary NOTIFY changed)
    Q_PROPERTY(bool loading MEMBER loading NOTIFY changed)
    Q_PROPERTY(bool travel MEMBER travel NOTIFY redraw)
    Q_PROPERTY(bool fitJob MEMBER fitJob NOTIFY redraw)
public:
    Preview();
    QVariantMap audit() const;
    void paint(QPainter *painter) override;
    Q_INVOKABLE void choose();
    Q_INVOKABLE void openFile(const QString &file);
signals:
    void changed();
    void redraw();
private:
    Toolpath job;
    QRectF extent, totalExtent;
    QFutureWatcher<Toolpath> watcher;
    QString name, summary;
    bool loading = false, travel = true, fitJob = false;
};
