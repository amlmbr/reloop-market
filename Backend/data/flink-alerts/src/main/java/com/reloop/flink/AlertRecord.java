package com.reloop.flink;

/**
 * Résultat de la règle, tel qu'il est remis à la base par la procédure {@code write_alert_p} : la base décide si cette écriture va dans {@code alerts}
 * (Flink propriétaire de la règle) ou dans {@code alerts_shadow} (mode shadow). {@code active == false} signifie « la condition a disparu ».
 */
public class AlertRecord {
    public String alertKey;
    public String alertType;
    public String severity;
    public String subject;
    public String message;
    public long raisedAtMillis;
    public boolean active;

    public AlertRecord() {
    }

    public AlertRecord(String alertKey, String alertType, String severity, String subject, String message, long raisedAtMillis, boolean active) {
        this.alertKey = alertKey;
        this.alertType = alertType;
        this.severity = severity;
        this.subject = subject;
        this.message = message;
        this.raisedAtMillis = raisedAtMillis;
        this.active = active;
    }

    @Override
    public String toString() {
        return alertKey + " " + severity + (active ? " active" : " résolue") + " : " + message;
    }
}
