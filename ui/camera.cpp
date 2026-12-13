#include "camera.h"
#include <QCryptographicHash>
#include <QFileDialog>
#include <QImageReader>
#include <QRegularExpression>
#include <QSettings>
#include <QStandardPaths>
#include <QUrl>
#include <cmath>

Camera::Camera(QObject *parent) : QObject(parent)
{
    connect(&process, &QProcess::readyReadStandardOutput, this, &Camera::readFrames);
    process.setStandardErrorFile(QProcess::nullDevice());
    timer.setSingleShot(true);
    connect(this, &Camera::planeChanged, this, &Camera::restore);
    connect(&timer, &QTimer::timeout, this, [this] {
        error = "Camera timed out";
        process.kill();
    });
    connect(&process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError e) {
        if (e == QProcess::FailedToStart) {
            timer.stop();
            streaming = false;
            error = "Capture program unavailable";
            emit changed();
        }
    });
    connect(&process, &QProcess::finished, this, [this](int code, QProcess::ExitStatus state) {
        timer.stop();
        if (streaming) {
            readFrames();
            streaming = false;
            buffer.clear();
            if (!stopping && error.isEmpty()) error = "Stream ended";
            emit changed();
            return;
        }
        const auto bytes = process.readAllStandardOutput();
        if (state == QProcess::NormalExit && code == 0 && error.isEmpty())
            accept(QImage::fromData(bytes, "JPEG"), pending);
        else {
            if (error.isEmpty()) error = "Capture failed · check source";
            emit changed();
        }
    });
}

Camera::~Camera()
{
    if (busy()) {
        process.disconnect(this);
        process.kill();
        process.waitForFinished(1000);
    }
}

void Camera::freeze()
{
    if (!streaming || stopping) return;
    stopping = true;
    timer.stop();
    process.kill();
}

void Camera::readFrames()
{
    if (!streaming) return;
    buffer += process.readAllStandardOutput();
    if (stopping || !error.isEmpty()) return;
    // MJPEG packets may span reads. Only decode the newest complete frame.
    const int end = buffer.lastIndexOf("\xff\xd9");
    if (end >= 0) {
        const auto begin = buffer.lastIndexOf("\xff\xd8", end);
        const auto packet = begin >= 0 && begin < end ? buffer.mid(begin, end+2-begin) : QByteArray();
        buffer.remove(0, end+2);
        QImage next = QImage::fromData(packet, "JPEG");
        if (!next.isNull()) {
            timer.start(12000);
            if (next.size() != frame.size()) accept(std::move(next), pending);
            else {
                frame = std::move(next);
                emit changed();
            }
        }
    }
    if (buffer.size() > 16*1024*1024) {
        error = "Invalid camera stream";
        process.kill();
    }
}

void Camera::capture(QString source)
{
    start(source, false);
}

void Camera::start(QString source, bool continuous)
{
    if (busy()) return;
    source = source.trimmed();
    clear();
    pending = source;
    QString program = "ffmpeg";
    QStringList args;
    if (source == "rpi0" && continuous) {
        program = QStandardPaths::findExecutable("rpicam-vid").isEmpty()
            ? "libcamera-vid" : "rpicam-vid";
        args = {"--camera","0","-n","-t","0","--width","1280","--height","960",
                "--codec","mjpeg","--framerate","5","-o","-"};
    } else if (source == "rpi0") {
        program = QStandardPaths::findExecutable("rpicam-still").isEmpty()
            ? "libcamera-still" : "rpicam-still";
        args = {"--camera","0","-n","-t","800","--width","1280","--height","960","-o","-"};
    } else {
        const QUrl url(source);
        const bool local = QRegularExpression("^/dev/video[0-9]+$").match(source).hasMatch();
        const bool network = QStringList{"http","https","rtsp"}.contains(url.scheme())
                             && url.isValid() && !url.host().isEmpty();
        if (!local && !network) {
            error = "Use rpi0, /dev/videoN or a stream URL";
            emit changed();
            return;
        }
        args = {"-nostdin","-v","error"};
        if (local) args << "-f" << "v4l2";
        else args << "-protocol_whitelist" << "http,https,tcp,tls,udp,rtp,rtsp";
        args << "-i" << source;
        if (!continuous) args << "-frames:v" << "1";
        args << "-vf" << (QString(continuous ? "fps=5," : "") + "scale=min(1600\\,iw):-2")
             << "-c:v" << "mjpeg" << "-q:v" << "3" << "-f" << "image2pipe" << "pipe:1";
    }
    timer.start(12000);
    buffer.clear();
    stopping = false;
    streaming = continuous;
    process.start(program, args);
    emit changed();
}

void Camera::choose()
{
    if (busy()) return;
    const auto path = QFileDialog::getOpenFileName(nullptr, "Bed photograph", {}, "Images (*.png *.jpg *.jpeg *.JPG *.JPEG *.PNG)");
    if (path.isEmpty()) return;
    QImageReader reader(path);
    reader.setAutoTransform(true);
    accept(reader.read(), path);
}

void Camera::clear()
{
    frame = {};
    sourceId.clear();
    restore();
}

void Camera::accept(QImage image, const QString &source)
{
    if (image.isNull()) {
        clear();
        error = "Cannot decode image";
        emit changed();
        return;
    }
    frame = std::move(image);
    sourceId = QString::fromLatin1(QCryptographicHash::hash(source.toUtf8(), QCryptographicHash::Sha256).toHex());
    restore();
}

QString Camera::key() const
{
    return QString("camera/%1/%2x%3/%4").arg(sourceId).arg(frame.width()).arg(frame.height())
        .arg(heightMm, 0, 'f', 3) + (bedSize == QSizeF(200,148) ? QString() :
            QString("/%1x%2").arg(bedSize.width()).arg(bedSize.height()));
}

void Camera::restore()
{
    aligned = false;
    points.clear();
    error.clear();
    if (available() && heightMm >= 0) {
        const auto saved = QSettings("PowerSpec", "Laser").value(key()).value<QPolygonF>();
        aligned = solve(saved, mapping, bedSize);
    }
    emit changed();
}

void Camera::restart()
{
    aligned = false;
    points.clear();
    error.clear();
    emit changed();
}

bool Camera::solve(const QPolygonF &corners, QTransform &result, QSizeF size)
{
    if (corners.size() != 4) return false;
    double previous = 0;
    for (int i = 0; i < 4; ++i) {
        const auto a = corners[(i+1)%4] - corners[i];
        const auto b = corners[(i+2)%4] - corners[(i+1)%4];
        const double cross = a.x()*b.y() - a.y()*b.x();
        if (!std::isfinite(cross) || std::abs(cross) < 25 || cross * previous < 0)
            return false;
        previous = cross;
    }
    const QPolygonF bed{{0,0},{size.width(),0},{size.width(),size.height()},{0,size.height()}};
    return QTransform::quadToQuad(corners, bed, result) && result.isInvertible();
}

void Camera::mark(QPointF pixel)
{
    if (aligned || heightMm < 0 || !QRectF(frame.rect()).contains(pixel)) return;
    error.clear();
    points << pixel;
    if (points.size() == 4) {
        if (solve(points, mapping, bedSize)) {
            aligned = true;
            QSettings settings("PowerSpec", "Laser");
            settings.setValue(key(), QVariant::fromValue(points));
            settings.sync();
            if (settings.status() != QSettings::NoError)
                error = "Calibration active · save failed";
        } else {
            points.clear();
            error = "Invalid corners · retry X0 Y0";
        }
    }
    emit changed();
}

QString Camera::message() const
{
    if (streaming && available()) return aligned ? "Live · aligned" : "Freeze to calibrate";
    if (busy()) return "Capturing…";
    if (!error.isEmpty()) return error;
    if (!available()) return "No image";
    if (heightMm < 0) return "Check object height in Focus";
    if (aligned) return QString("Aligned · %1 mm").arg(heightMm);
    const QStringList labels{"X0 Y0", QString("X%1 Y0").arg(bedSize.width()),
        QString("X%1 Y%2").arg(bedSize.width()).arg(bedSize.height()),
        QString("X0 Y%1").arg(bedSize.height())};
    return "Tap " + labels.at(points.size());
}
