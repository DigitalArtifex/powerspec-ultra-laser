#include <QTemporaryDir>
#include "toolpath.h"
#include <QTemporaryFile>
#include <cmath>

static Toolpath parse(const QByteArray &text)
{
    QTemporaryFile file;
    if (!file.open() || file.write(text) != text.size() || !file.flush())
        qFatal("Failed to write temporary G-code");
    return readProgram(file.fileName());
}

int main()
{
    QTemporaryDir dir;
    const auto out = dir.filePath("out.nc");
    if (!parse("G21G90\nG0X0Y0\nG1X10").exportCopy(out+"zero",{1,1}).isEmpty()) qFatal("Origin export failed");
    const auto src = parse("G21 G90\nG0 X10Y20\nG1 X50 (X15) ; Y19\nY80\nM5\n");
    if (!src.exportCopy(out,{-5,3}).isEmpty() || readProgram(out).bounds(false)!=QRectF(5,23,40,60) ||
        !readProgram(out).source.contains("(X15) ; Y19") || src.exportCopy(out,{1,1}).isEmpty() ||
        src.exportCopy(out+"bad",{170,0}).isEmpty() ||
        src.exportCopy(out+"small",{1,1}, QRectF(0,0,40,40)) != "Outside bed" ||
        parse("G21G91\nG0X2Y5\nG1X10").exportCopy(out+"rel",{1,1}).isEmpty()) qFatal("Export validation failed");
    const auto travel = parse("G0 X30 Y40\nG1 X50").placedTravel({-10,-20});
    if (travel.boundingRect() != QRectF(0,0,20,20)) qFatal("Incorrect rapid origin");
    const auto live = parse("M4 S420\nG1 X2 S750\nS100");
    if (live.peakS != 750 || !live.dynamicMode || live.constantMode || !live.endsEnabled)
        qFatal("Missed dynamic command or missing stop");
    const auto stopped = parse("M3 S25\nG1 X2\nM5");
    if (stopped.endsEnabled || !stopped.constantMode || parse("G1X2S-1").error.isEmpty())
        qFatal("Power audit failed");
    const auto sample = parse("g21g90\nG0X30Y40\nM4S300\nG1X150F300\n"
                              "G3X150Y100I0J30\nX30Y100I-60J0 (semicircle)\nM5\n");
    if (!sample.error.isEmpty() || sample.moves != 4 || sample.powered.isEmpty()
        || sample.bounds(false).top() != 40 || sample.bounds().top() != 0)
        qFatal("Modal arcs or rapid bounds failed");
    const auto inch = parse("G20G91\nG1 X1\nY.5 ; half inch\nG21 G90 G92 X0\nX2\nM30\nX400");
    if (std::abs(inch.feed.currentPosition().x()-27.4) > 1e-6 ||
        std::abs(inch.feed.currentPosition().y()-12.7) > 1e-6)
        qFatal("Units, offsets or program end failed");
    if (parse("G2 X10 R5").bounds().bottom() < 4.99 ||
        parse("G3 X10 R5").bounds().top() > -4.99 ||
        parse("G3 X10 R-10").bounds().height() < 18 ||
        parse("G2 I5 J0").bounds().height() < 9.99)
        qFatal("Arc direction, major arc or full circle failed");
    for (auto input : {"G1X1\nG2X10R2", "G1X1\nG53 X2", "G1X1\nG1Xoops"}) {
        auto rejected = parse(input);
        if (!rejected.error.startsWith("Line 2") || rejected.moves)
            qFatal("Partial or malformed program accepted");
    }
}
