#include "preview.h"
#include <QFileDialog>
#include <QPainter>
#include <QtConcurrentRun>

static const QRectF bed(0, 0, 200, 148);

Preview::Preview()
{
    connect(this, &Preview::redraw, this, [this] { update(); });
    connect(&watcher, &QFutureWatcher<Toolpath>::finished, this, [this] {
        job = watcher.result();
        extent = job.bounds(false);
        loading = false;
        summary = job.error;
        if (summary.isEmpty()) {
            summary = QString("%1 moves · %2 × %3 mm")
                .arg(job.moves).arg(extent.width(), 0, 'f', 2).arg(extent.height(), 0, 'f', 2);
            totalExtent = job.bounds();
            if (!bed.contains(totalExtent.topLeft()) || !bed.contains(totalExtent.bottomRight()))
                summary.prepend("Outside bed · ");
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
    extent = {};
    totalExtent = {};
    emit changed();
    update();
    watcher.setFuture(QtConcurrent::run(readProgram, file));
}

void Preview::paint(QPainter *p)
{
    p->fillRect(boundingRect(), QColor("#101c29"));
    if (width() < 24 || height() < 24)
        return;
    QRectF view = bed;
    const QRectF visible = fitJob ? extent : totalExtent;
    if (!visible.isNull()) {
        const auto padded = visible.adjusted(-2,-2,2,2);
        view = fitJob ? padded : bed.united(padded);
    }
    const double scale = std::min((width()-16)/view.width(), (height()-16)/view.height());
    p->translate(width()/2, height()/2);
    p->scale(scale, -scale);
    p->translate(-view.center());
    p->fillRect(bed, QColor("#172836"));
    p->setPen(QPen(QColor("#284051"), 0));
    for (int x = 10; x < bed.width(); x += 10)
        p->drawLine(x, 0, x, 148);
    for (int y = 10; y < bed.height(); y += 10)
        p->drawLine(0, y, 200, y);
    p->setPen(QPen(QColor("#69859a"), 0));
    p->drawRect(bed);
    p->setRenderHint(QPainter::Antialiasing);
    if (travel)
        p->strokePath(job.travel, QPen(QColor("#99afcb"), 0, Qt::DashLine));
    p->strokePath(job.feed, QPen(QColor("#65e1ca"), 1.6/scale));
    p->strokePath(job.powered, QPen(QColor("#ffbe70"), 1.8/scale));
}

QVariantMap Preview::audit() const
{
    if (loading || !job.moves || !job.error.isEmpty())
        return {};
    return {{"peak", job.peakS}, {"constant", job.constantMode},
            {"dynamic", job.dynamicMode}, {"enabled", job.endsEnabled},
            {"outside", !bed.contains(totalExtent.topLeft()) ||
                        !bed.contains(totalExtent.bottomRight())}};
}
