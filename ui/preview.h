#pragma once
#include "toolpath.h"
#include "camera.h"
#include <QFutureWatcher>
#include <QQuickPaintedItem>

class Preview : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QSizeF bedSize READ bedSize WRITE setBedSize NOTIFY changed)
    Q_PROPERTY(Camera *camera READ camera CONSTANT)
    Q_PROPERTY(QPointF offset READ offset NOTIFY changed)
    Q_PROPERTY(bool overlay MEMBER overlay NOTIFY redraw)
    Q_PROPERTY(QVariantMap audit READ audit NOTIFY changed)
    Q_PROPERTY(QString name MEMBER name NOTIFY changed)
    Q_PROPERTY(QString summary MEMBER summary NOTIFY changed)
    Q_PROPERTY(bool loading MEMBER loading NOTIFY changed)
    Q_PROPERTY(bool travel MEMBER travel NOTIFY redraw)
    Q_PROPERTY(bool fitJob MEMBER fitJob NOTIFY redraw)
public:
    Preview();
    QSizeF bedSize() const { return bed.size(); }
    void setBedSize(QSizeF size);
    Camera *camera() { return &capture; }
    QPointF offset() const { return shift; }
    Q_INVOKABLE void tap(QPointF point);
    Q_INVOKABLE void moveBy(double dx, double dy);
    Q_INVOKABLE void resetPlacement();
    Q_INVOKABLE void setOffset(double x, double y);
    Q_INVOKABLE void centerDesign();
    QVariantMap audit() const;
    void paint(QPainter *painter) override;
    Q_INVOKABLE QString exportCopy();
    Q_INVOKABLE void choose();
    Q_INVOKABLE void openFile(const QString &file);
signals:
    void changed();
    void redraw();
private:
    QRectF bed{0, 0, 200, 148};
    Camera capture;
    QPointF shift;
    bool overlay = true;
    QRectF imageArea() const;
    QRectF viewArea() const;
    void place(QPointF next);
    Toolpath job;
    QRectF extent, totalExtent;
    QFutureWatcher<Toolpath> watcher;
    QString name, summary;
    bool loading = false, travel = true, fitJob = false;
};
