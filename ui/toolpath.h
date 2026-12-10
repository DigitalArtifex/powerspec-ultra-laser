#pragma once
#include <QPainterPath>

struct Toolpath {
    QPainterPath travel, feed, powered;
    QString error;
    int moves = 0;
    QRectF bounds(bool includeTravel = true) const;
};

Toolpath readProgram(const QString &fileName);
