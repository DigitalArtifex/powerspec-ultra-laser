#include "camera.h"
#include <QCoreApplication>
#include <QFile>
#include <QSettings>
#include <QStandardPaths>
#include <QTemporaryDir>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    auto binary = QStandardPaths::findExecutable("ffmpeg");
    if (binary.isEmpty()) return 77;
    QTemporaryDir dir;
    if (!dir.isValid()) return 1;
    QSettings::setPath(QSettings::NativeFormat, QSettings::UserScope, dir.path());
    QFile wrapper(dir.filePath("ffmpeg"));
    if (!wrapper.open(QIODevice::WriteOnly)) return 2;
    // Substitute a synthetic video input while keeping the real output filters.
    wrapper.write("#!/bin/sh\nwhile [ \"$#\" -gt 0 ] && [ \"$1\" != -i ]; do shift; done\n"
                  "shift 2\nexec \"$ENCODER\" -v error -re -f lavfi -i testsrc2=size=320x240:rate=10 \"$@\"\n");
    wrapper.close();
    wrapper.setPermissions(QFile::ReadOwner | QFile::ExeOwner);
    qputenv("ENCODER", binary.toUtf8());
    qputenv("PATH", dir.path().toUtf8());
    Camera camera;
    int frames = 0, round = 0;
    QImage first;
    QObject::connect(&camera, &Camera::changed, [&] {
        if (camera.live() && camera.available()) {
            if (++frames == 1) first = camera.image();
            if (frames == 3) {
                if (first == camera.image()) return app.exit(3);
                camera.freeze();
            }
        } else if (!camera.busy() && camera.available() && frames >= 3) {
            frames = 0;
            if (round++) return app.exit(camera.calibrated() ? 0 : 4);
            camera.mark({10,220}); camera.mark({300,220});
            camera.mark({300,10}); camera.mark({10,10});
            if (!camera.calibrated()) return app.exit(5);
            QTimer::singleShot(0, [&] { camera.watch("/dev/video0"); });
        }
    });
    QTimer::singleShot(8000, [&] { app.exit(6); });
    camera.watch("/dev/video0");
    return app.exec();
}
