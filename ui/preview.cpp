#include "preview.h"
#include <cmath>
#include <QFileDialog>
#include <QPainter>
#include <QtConcurrentRun>

void Preview::setBedSize(QSizeF size)
{
    if (size.isEmpty() || size == bed.size()) return;
    bed.setSize(size);
    capture.setBedSize(size);
    if (job.moves) resetPlacement();
    else { emit changed(); update(); }
}

Preview::Preview()
{
    connect(&capture, &Camera::changed, this, [this] { update(); });
    connect(this, &Preview::redraw, this, [this] { update(); });
    connect(&watcher, &QFutureWatcher<Toolpath>::finished, this, [this] {
        job = watcher.result();
        extent = job.bounds(false);
        loading = false;
        summary = job.error;
        if (summary.isEmpty()) {
            totalExtent = job.bounds();
            place({});
            return;
        }
        emit changed();
        update();
    });
}

void Preview::choose()
{
    const QString path = QFileDialog::getOpenFileName(nullptr, "Import G-code", {},
        "G-code (*.gcode *.nc *.tap *.ngc *.gc *.GCODE *.NC);;All files (*)");
    if (!path.isEmpty())
        openFile(path);
}

void Preview::openFile(const QString &file)
{
    if (loading)
        return;
    name = QFileInfo(file).fileName();
    loading = true;
    summary = "Reading…";
    job = {};
    shift = {};
    extent = {};
    totalExtent = {};
    emit changed();
    update();
    watcher.setFuture(QtConcurrent::run(readProgram, file));
}

QRectF Preview::imageArea() const
{
    const QSizeF size = QSizeF(capture.image().size()).scaled(boundingRect().size(), Qt::KeepAspectRatio);
    return QRectF((width()-size.width())/2, (height()-size.height())/2, size.width(), size.height());
}

void Preview::tap(QPointF point)
{
    if (!overlay || !capture.available() || capture.calibrated()) return;
    const auto area = imageArea();
    if (area.contains(point))
        capture.mark((point-area.topLeft()) * (capture.image().width()/area.width()));
}

QRectF Preview::viewArea() const
{
    if (overlay && capture.calibrated()) return bed;
    const QRectF visible = (fitJob ? extent : totalExtent).translated(shift);
    if (visible.isNull()) return bed;
    const auto padded = visible.adjusted(-2,-2,2,2);
    return fitJob ? padded : bed.united(padded);
}

void Preview::place(QPointF next)
{
    shift = QPointF(std::round(next.x()*1000)/1000, std::round(next.y()*1000)/1000);
    auto all = job.placedTravel(shift);
    all.addPath(job.feed.translated(shift));
    all.addPath(job.powered.translated(shift));
    totalExtent = all.boundingRect().translated(-shift);
    summary = QString("%1 moves · %2 × %3 mm")
        .arg(job.moves).arg(extent.width(), 0, 'f', 2).arg(extent.height(), 0, 'f', 2);
    if (audit().value("outside").toBool())
        summary.prepend("Outside bed · ");
    emit changed();
    update();
}

void Preview::resetPlacement()
{
    if (job.moves) place({});
}

void Preview::moveBy(double dx, double dy)
{
    if (!overlay || !capture.calibrated() || !job.moves || width() <= 16 || height() <= 16)
        return;
    const double scale = std::min((width()-16)/bed.width(), (height()-16)/bed.height());
    place(shift + QPointF(dx,-dy)/scale);
}

void Preview::paint(QPainter *p)
{
    p->fillRect(boundingRect(), QColor("#101c29"));
    if (width() < 24 || height() < 24)
        return;
    if (overlay && capture.available() && !capture.calibrated()) {
        const auto area = imageArea();
        p->drawImage(area, capture.image());
        p->setPen(QPen(Qt::black, 2));
        p->setBrush(QColor("#65e1ca"));
        for (auto point : capture.markers())
            p->drawEllipse(area.topLeft() + point * (area.width()/capture.image().width()), 5, 5);
        return;
    }
    const QRectF view = viewArea();
    const double scale = std::min((width()-16)/view.width(), (height()-16)/view.height());
    p->translate(width()/2, height()/2);
    p->scale(scale, -scale);
    p->translate(-view.center());
    p->fillRect(bed, QColor("#172836"));
    p->setPen(QPen(QColor("#284051"), 0));
    for (int x = 10; x < bed.width(); x += 10)
        p->drawLine(QPointF(x, 0), QPointF(x, bed.height()));
    for (int y = 10; y < bed.height(); y += 10)
        p->drawLine(QPointF(0, y), QPointF(bed.width(), y));
    if (overlay && capture.calibrated()) {
        p->save();
        p->setClipRect(bed);
        p->setRenderHint(QPainter::SmoothPixmapTransform);
        p->setOpacity(0.77);
        p->setWorldTransform(capture.transform(), true);
        p->drawImage(QPointF(), capture.image());
        p->restore();
    }
    p->setPen(QPen(QColor("#69859a"), 0));
    p->drawRect(bed);
    p->setRenderHint(QPainter::Antialiasing);
    if (travel)
        p->strokePath(job.placedTravel(shift), QPen(QColor("#99afcb"), 0, Qt::DashLine));
    p->translate(shift);
    p->strokePath(job.feed, QPen(QColor("#65e1ca"), 1.6/scale));
    p->strokePath(job.powered, QPen(QColor("#ffbe70"), 1.8/scale));
}

QVariantMap Preview::audit() const
{
    if (loading || !job.moves || !job.error.isEmpty())
        return {};
    return {{"peak", job.peakS}, {"constant", job.constantMode},
            {"dynamic", job.dynamicMode}, {"enabled", job.endsEnabled},
            {"outside", !bed.contains(totalExtent.topLeft() + shift) ||
                        !bed.contains(totalExtent.bottomRight() + shift)}};
}

void Preview::setOffset(double x, double y)
{
    if (job.moves && std::isfinite(x) && std::isfinite(y) && std::abs(x)<=10000 && std::abs(y)<=10000)
        place({x,y});
}

void Preview::centerDesign()
{
    if (job.moves) place(bed.center() - extent.center());
}

QString Preview::exportCopy()
{
    const auto path = QFileDialog::getSaveFileName(nullptr, "Export positioned copy",
        QFileInfo(name).completeBaseName()+"-placed.nc", "G-code (*.nc *.gcode)",
        nullptr, QFileDialog::DontConfirmOverwrite);
    if (path.isEmpty()) return {};
    const auto reason = job.exportCopy(path, shift, bed);
    return reason.isEmpty() ? "Saved " + QFileInfo(path).fileName() : reason;
}
