#include "camera.h"
#include <QLineF>

int main()
{
    const QPolygonF pixels{{80,480},{740,510},{660,30},{120,20}};
    const QPolygonF bed{{0,0},{200,0},{200,148},{0,148}};
    QTransform map;
    if (!Camera::solve(pixels, map)) return 1;
    for (int i = 0; i < 4; ++i)
        if (QLineF(map.map(pixels[i]), bed[i]).length() > 1e-6) return 2;
    if (Camera::solve({pixels[0],pixels[2],pixels[1],pixels[3]}, map)) return 3;
    if (Camera::solve({pixels[0],pixels[0],pixels[2],pixels[3]}, map)) return 4;
    if (Camera::solve({{0,0},{100,0},{200,0},{0,100}}, map)) return 5;
    return 0;
}
