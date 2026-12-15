package com.reloop.stock.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.generator.EventType;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/** Contrôle qualité d'un exemplaire. Historique APPEND-ONLY : le rôle d'exécution n'a ni UPDATE ni DELETE sur cette table ; toutes les colonnes sont `updatable = false` et l'entité n'a aucun setter, Hibernate n'émet donc jamais d'UPDATE. */
@Entity
@Table(name = "quality_checks")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class QualityCheck {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "unit_id", nullable = false, updatable = false)
    private Unit unit;

    @Column(name = "check_type", nullable = false, updatable = false)
    private String checkType;

    @Column(name = "result", nullable = false, updatable = false)
    private String result;

    @Column(name = "grade", updatable = false)
    private String grade;

    /** Mesures (jsonb) : document JSON sérialisé par le mapper. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "measurements", nullable = false, updatable = false, columnDefinition = "jsonb")
    private String measurements;

    @Column(name = "notes", updatable = false)
    private String notes;

    @Column(name = "inspector", nullable = false, updatable = false)
    private String inspector;

    @Generated(event = EventType.INSERT)
    @Column(name = "checked_at", insertable = false, updatable = false)
    private OffsetDateTime checkedAt;

    public QualityCheck(Unit unit, String checkType, String result, String grade, String measurementsJson, String notes, String inspector) {
        this.unit = unit;
        this.checkType = checkType;
        this.result = result;
        this.grade = grade;
        this.measurements = measurementsJson;
        this.notes = notes;
        this.inspector = inspector;
    }
}
