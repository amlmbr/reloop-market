package com.reloop.orders.entity;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.generator.EventType;
import org.hibernate.type.SqlTypes;

/**
 * Commande. Racine d'agrégat de ses lignes (cascade PERSIST). Le client est une relation LOCALE (même schéma `orders`, clé étrangère en base). Les références produit
 * (`order_items.product_id`) sont des identifiants EXTERNES du catalogue MongoDB : aucune relation JPA vers lui.
 * Le STATUT n'est jamais modifié par un setter : chaque transition est un UPDATE conditionnel à l'état attendu (OrderRepository#updateStatus), seul capable de
 * départager deux changements concurrents ; la base refuse en plus toute transition absente de order_status_transitions (déclencheur).
 */
@Entity(name = "CustomerOrder")   // « Order » est un mot réservé de JPQL (ORDER BY) : le nom d'entité des requêtes est CustomerOrder
@Table(name = "orders")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Order {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "customer_id", nullable = false, updatable = false)
    private Customer customer;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "total_cents", nullable = false, updatable = false)
    private long totalCents;

    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "currency", nullable = false, updatable = false, length = 3, columnDefinition = "char(3)")
    private String currency;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    @Generated(event = EventType.INSERT)
    @Column(name = "created_at", insertable = false, updatable = false)
    private OffsetDateTime createdAt;

    /** Tenu par le déclencheur touch_updated_at ; lecture seule. */
    @Column(name = "updated_at", insertable = false, updatable = false)
    private OffsetDateTime updatedAt;

    @OneToMany(mappedBy = "order", fetch = FetchType.LAZY, cascade = CascadeType.PERSIST)
    @OrderBy("productId ASC")
    private List<OrderItem> items = new ArrayList<>();

    private Order(Customer customer, long totalCents) {
        this.customer = customer;
        this.totalCents = totalCents;
        this.currency = "EUR";
        this.status = "PENDING";
    }

    /** Nouvelle commande : toujours au statut PENDING (la base refuse tout autre statut à la création). */
    public static Order create(Customer customer, long totalCents) {
        return new Order(customer, totalCents);
    }

    public OrderItem addItem(int productId, String sku, String name, int quantity, long unitPriceCents, long listUnitPriceCents, int discountPercent) {
        OrderItem item = new OrderItem(this, productId, sku, name, quantity, unitPriceCents, listUnitPriceCents, discountPercent);
        items.add(item);
        return item;
    }
}
