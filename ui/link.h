#pragma once
#include <QProcess>
#include <QSettings>
#include <QTemporaryDir>
#include <QRegularExpression>
#include <QTimer>
#include <QFile>

class Link : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString host READ host NOTIFY changed)
    Q_PROPERTY(int port READ port NOTIFY changed)
    Q_PROPERTY(QString problem READ problem NOTIFY changed)
    Q_PROPERTY(bool kiosk READ kiosk CONSTANT)
public:
    explicit Link(bool local, bool restore) : locked(local) {
        connect(&ssh, &QProcess::finished, this, [this] {
            if (switching) return;
            error = QString::fromLocal8Bit(ssh.readAllStandardError()).trimmed().right(300);
            if (error.isEmpty()) error = "SSH disconnected";
            emit changed();
            retry.start(5000);
        });
        connect(&ssh, &QProcess::errorOccurred, this, [this](QProcess::ProcessError e) {
            if (e == QProcess::FailedToStart) {
                error = "OpenSSH client unavailable";
                emit changed();
            }
        });
        retry.setSingleShot(true);
        connect(&retry, &QTimer::timeout, this, &Link::start);
        if (!locked && restore) {
            QSettings prefs("PowerSpec","Laser");
            select(prefs.value("remote/host").toString(), prefs.value("remote/port",22).toInt());
        }
    }
    ~Link() override { stop(); }
    QString host() const { return target; }
    int port() const { return number; }
    QString problem() const { return error; }
    bool kiosk() const { return locked; }
    QString path() const {
        return target.isEmpty() ? "/run/powerspec/control.sock" : folder.filePath("control");
    }
    Q_INVOKABLE bool select(QString name, int p) {
        name = name.trimmed();
        static const QRegularExpression valid("^(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*$");
        if (locked || (!name.isEmpty() && (!valid.match(name).hasMatch() || p<1 || p>65535)))
            return false;
        stop();
        target = name;
        number = name.isEmpty() ? 22 : p;
        QSettings prefs("PowerSpec","Laser");
        prefs.setValue("remote/host",target);
        prefs.setValue("remote/port",number);
        error.clear();
        emit switched();
        start();
        emit changed();
        return true;
    }
signals:
    void changed();
    void switched();
private:
    QTemporaryDir folder;
    QProcess ssh;
    QTimer retry;
    bool locked, switching = false;
    int number = 22;
    QString target, error;
    void stop() {
        switching = true;
        retry.stop();
        if (ssh.state()!=QProcess::NotRunning) {
            ssh.kill();
            ssh.waitForFinished(2000);
        }
        switching = false;
    }
    void start() {
        if (target.isEmpty()) return;
        if (!folder.isValid()) { error="Cannot create SSH socket directory"; emit changed(); return; }
        QFile::remove(path());
        error.clear();
        emit changed();
        ssh.start("ssh", {"-NT","-S","none","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
            "-o","ExitOnForwardFailure=yes","-o","ConnectTimeout=6","-o","ServerAliveInterval=5",
            "-o","ServerAliveCountMax=2","-p",QString::number(number),
            "-L",path()+":/run/powerspec/control.sock",target});
    }
};
