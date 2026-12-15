package com.reloop.orders.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * Remise « acheté avec » publiée (une publication désactive les précédentes, aucune suppression). Les deux produits sont des identifiants EXTERNES (catalogue).
 * Lue ici ; la publication (remplacement de l'ensemble sous verrou de table, upsert) est du SQL explicite de OfferRepository.
 */
@Entity
@Table(name = "cross_sell_offers")
@IdClass(CrossSellOfferId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CrossSellOffer {
    @Id
    @Column(name = "trigger_product_id")
    private int triggerProductId;

    @Id
    @Column(name = "offered_product_id")
    private int offeredProductId;

    @JdbcTypeCode(SqlTypes.SMALLINT)
    @Column(name = "discount_percent", nullable = false)
    private int discountPercent;

    @Column(name = "score", nullable = false)
    private double score;

    @Column(name = "model_version", nullable = false)
    private String modelVersion;

    @Column(name = "active", nullable = false)
    private boolean active;

    @Column(name = "published_by", nullable = false)
    private String publishedBy;
}
