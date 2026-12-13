#pragma once
#include <QPainterPath>

struct Toolpath {
    QPainterPath travel, feed, powered;
    QString error;
    QByteArray source;
    QString exportCopy(const QString &path, QPointF shift, QRectF bed = QRectF(0,0,200,148)) const;
    bool initialRapid = false;
    bool originRapid = false;
    QPainterPath placedTravel(QPointF shift) const;
    int moves = 0;
    double peakS = 0;
    bool constantMode = false;
    bool dynamicMode = false;
    bool endsEnabled = false;
    QRectF bounds(bool includeTravel = true) const;
};

Toolpath readProgram(const QString &fileName);
