package com.reloop.orders.entity;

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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.generator.EventType;
import org.hibernate.type.SqlTypes;

/**
 * Ligne de commande : photographie HISTORIQUE (SKU, nom, prix au moment de la commande), jamais recalculée. `product_id` est un identifiant externe (catalogue).
 * `line_total_cents` est une colonne GÉNÉRÉE par la base (quantité × prix unitaire) : lue, jamais écrite.
 */
@Entity
@Table(name = "order_items")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class OrderItem {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "order_id", nullable = false, updatable = false)
    private Order order;

    @Column(name = "product_id", nullable = false, updatable = false)
    private int productId;

    @Column(name = "product_sku", nullable = false, updatable = false)
    private String productSku;

    @Column(name = "product_name", nullable = false, updatable = false)
    private String productName;

    @Column(name = "quantity", nullable = false, updatable = false)
    private int quantity;

    @Column(name = "unit_price_cents", nullable = false, updatable = false)
    private long unitPriceCents;

    @Generated(event = EventType.INSERT)
    @Column(name = "line_total_cents", insertable = false, updatable = false)
    private Long lineTotalCents;

    @JdbcTypeCode(SqlTypes.SMALLINT)
    @Column(name = "discount_percent", nullable = false, updatable = false)
    private int discountPercent;

    @Column(name = "list_unit_price_cents", updatable = false)
    private Long listUnitPriceCents;

    OrderItem(Order order, int productId, String sku, String name, int quantity, long unitPriceCents, long listUnitPriceCents, int discountPercent) {
        this.order = order;
        this.productId = productId;
        this.productSku = sku;
        this.productName = name;
        this.quantity = quantity;
        this.unitPriceCents = unitPriceCents;
        this.listUnitPriceCents = listUnitPriceCents;
        this.discountPercent = discountPercent;
    }
}
