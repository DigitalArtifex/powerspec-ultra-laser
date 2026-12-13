#pragma once
#include <QObject>
#include <QImage>
#include <QProcess>
#include <QPolygonF>
#include <QTimer>
#include <QTransform>

class Camera : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool live READ live NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(bool calibrated READ calibrated NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(double plane MEMBER heightMm NOTIFY planeChanged)
public:
    explicit Camera(QObject *parent = nullptr);
    ~Camera() override;
    bool busy() const { return process.state() != QProcess::NotRunning; }
    bool available() const { return !frame.isNull(); }
    bool calibrated() const { return aligned; }
    QString message() const;
    bool live() const { return streaming; }
    Q_INVOKABLE void watch(QString source) { start(source, true); }
    Q_INVOKABLE void freeze();
    Q_INVOKABLE void capture(QString source);
    Q_INVOKABLE void choose();
    Q_INVOKABLE void clear();
    Q_INVOKABLE void restart();
    void mark(QPointF pixel);
    const QImage &image() const { return frame; }
    const QPolygonF &markers() const { return points; }
    const QTransform &transform() const { return mapping; }
    static bool solve(const QPolygonF &corners, QTransform &result, QSizeF size = QSizeF(200,148));
    void setBedSize(QSizeF size) { bedSize = size; restore(); }
signals:
    void changed();
    void planeChanged();
private:
    QSizeF bedSize{200,148};
    void start(QString source, bool continuous);
    void readFrames();
    QByteArray buffer;
    bool streaming = false, stopping = false;
    void restore();
    void accept(QImage image, const QString &source);
    QString key() const;
    QProcess process;
    QTimer timer;
    QImage frame;
    QPolygonF points;
    QTransform mapping;
    QString sourceId, pending, error;
    double heightMm = 0;
    bool aligned = false;
};
