#pragma once
#include <QPainterPath>

struct Toolpath {
    QPainterPath travel, feed, powered;
    QString error;
    int moves = 0;
    double peakS = 0;
    bool constantMode = false;
    bool dynamicMode = false;
    bool endsEnabled = false;
    QRectF bounds(bool includeTravel = true) const;
};

Toolpath readProgram(const QString &fileName);
