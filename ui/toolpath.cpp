#include "toolpath.h"
#include <QMap>
#include <QFile>
#include <QFileInfo>
#include <QLineF>
#include <QRegularExpression>
#include <cmath>

QRectF Toolpath::bounds(bool includeTravel) const
{
    QPainterPath all;
    if (includeTravel || (feed.isEmpty() && powered.isEmpty()))
        all = travel;
    all.addPath(feed);
    all.addPath(powered);
    return all.boundingRect();
}

// Coordinates stay in Cartesian work space. Reflect Qt's arc angles for Y-up.
static bool appendArc(QPainterPath &path, QPointF start, QPointF end,
                      QPointF offset, bool clockwise, bool useRadius, double r)
{
    QPointF center = start + offset;
    if (useRadius) {
        const QPointF chord = end - start;
        const double length = std::hypot(chord.x(), chord.y());
        if (length == 0 || length > 2 * std::abs(r) + 1e-7)
            return false;
        double height = std::sqrt(std::max(0., r*r - length*length/4));
        if (clockwise != (r < 0))
            height = -height;
        center = (start + end) / 2 + QPointF(-chord.y(), chord.x()) * (height / length);
    }
    const double radius = QLineF(center, start).length();
    if (radius < 1e-7 || std::abs(QLineF(center, end).length() - radius) > 0.02)
        return false;
    const double begin = QLineF(center, start).angle();
    double sweep = QLineF(center, end).angle() - begin;
    if (clockwise && sweep <= 0)
        sweep += 360;
    if (!clockwise && sweep >= 0)
        sweep -= 360;
    path.arcTo(QRectF(center.x()-radius, center.y()-radius, 2*radius, 2*radius), begin, sweep);
    return true;
}

Toolpath readProgram(const QString &fileName)
{
    QFile file(fileName);
    Toolpath result;
    int number = 0;
    auto fail = [&](QString reason) {
        Toolpath failed;
        failed.error = number ? QString("Line %1 · %2").arg(number).arg(reason) : reason;
        return failed;
    };
    if (!QFileInfo(file).isFile() || !file.open(QIODevice::ReadOnly))
        return fail("Cannot open G-code file");
    constexpr int maxBytes = 32 * 1024 * 1024;
    if (file.size() > maxBytes)
        return fail("File exceeds 32 MiB");
    const QRegularExpression word(R"(([A-Z])\s*([+-]?(?:\d+\.?\d*|\.\d+)))");
    const QRegularExpression comments(R"(\([^()]*\))");
    QPointF position, origin;
    double unit = 1, power = 0;
    int motion = 0;
    bool absolute = true, spindle = false;
    while (!file.atEnd()) {
        ++number;
        const QByteArray raw = file.readLine(8193);
        if (raw.size() > 8192 || file.pos() > maxBytes)
            return fail("Input too long");
        QString line = QString::fromUtf8(raw).toUpper();
        line.remove(comments);
        line = line.section(';', 0, 0).trimmed();
        if (line.isEmpty() || line == "%")
            continue;
        QMap<QChar, double> values;
        bool setOrigin = false, stop = false, dwell = false;
        for (int i = 0; i < line.size();) {
            if (line[i].isSpace()) {
                ++i;
                continue;
            }
            const auto match = word.match(line, i, QRegularExpression::NormalMatch,
                                          QRegularExpression::AnchorAtOffsetMatchOption);
            if (!match.hasMatch())
                return fail("Invalid word near " + line.mid(i, 12));
            i = match.capturedEnd();
            const QChar key = match.captured(1).front();
            const double v = match.captured(2).toDouble();
            if (!std::isfinite(v) || std::abs(v) > 1e8)
                return fail("Number out of range");
            if (key == 'G') {
                if (v >= 0 && v <= 3 && v == int(v))
                    motion = int(v);
                else if (v == 20 || v == 21)
                    unit = v == 20 ? 25.4 : 1;
                else if (v == 90 || v == 91)
                    absolute = v == 90;
                else if (v == 92)
                    setOrigin = true;
                else if (v == 4)
                    dwell = true;
                else if (v != 17 && v != 94 && v != 91.1 && v != 54 && v != 40 && v != 49)
                    return fail("Unsupported " + match.captured());
            } else if (key == 'M') {
                result.constantMode |= v == 3;
                result.dynamicMode |= v == 4;
                if (v == 3 || v == 4 || v == 5)
                    spindle = v != 5;
                else if (v == 2 || v == 30)
                    stop = true;
                else if (v != 7 && v != 8 && v != 9 && v != 0 && v != 1)
                    return fail("Unsupported " + match.captured());
            } else if (QStringLiteral("XYZIJRSFNP").contains(key) && !values.contains(key)) {
                values.insert(key, v);
            } else {
                return fail("Unexpected " + match.captured());
            }
        }
        power = values.value('S', power);
        if (power < 0)
            return fail("Negative S command");
        result.peakS = std::max(result.peakS, power);
        result.endsEnabled = spindle && !stop;
        if (values.contains('P') && !dwell)
            return fail("Unsupported P word");
        const bool arcWords = values.contains('I') || values.contains('J') || values.contains('R');
        if (setOrigin) {
            if (values.contains('X')) origin.setX(position.x() - unit * values['X']);
            if (values.contains('Y')) origin.setY(position.y() - unit * values['Y']);
        } else if (values.contains('X') || values.contains('Y') || arcWords) {
            if (dwell || (motion < 2 && arcWords))
                return fail("Conflicting motion words");
            QPointF target = position;
            const QPointF base = absolute ? origin : position;
            if (values.contains('X')) target.setX(base.x() + unit * values['X']);
            if (values.contains('Y')) target.setY(base.y() + unit * values['Y']);
            QPainterPath &path = motion == 0 ? result.travel :
                                 spindle && power > 0 ? result.powered : result.feed;
            path.moveTo(position);
            if (motion < 2) {
                path.lineTo(target);
            } else {
                const bool useRadius = values.contains('R');
                if (useRadius && (values.contains('I') || values.contains('J')))
                    return fail("Mixed arc formats");
                const QPointF offset(values.value('I'), values.value('J'));
                if (!appendArc(path, position, target, offset * unit, motion == 2,
                               useRadius, unit * values.value('R')))
                    return fail("Invalid XY arc");
            }
            position = target;
            if (++result.moves > 500000)
                return fail("More than 500000 moves");
        }
        if (stop)
            break;
    }
    if (file.error() != QFileDevice::NoError)
        return fail(file.errorString());
    if (result.travel.isEmpty() && result.feed.isEmpty() && result.powered.isEmpty())
        return fail("No XY motion found");
    return result;
}
