package com.reloop.orders.service;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import com.reloop.orders.dto.CancelOrderRequest;
import com.reloop.orders.dto.CreateOrderRequest;
import com.reloop.orders.dto.OrderDetailResponse;
import com.reloop.orders.dto.OrderPageResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.PaymentSessionResponse;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.jwt.Jwt;

/**
 * Cas d'usage des commandes : création idempotente (transaction locale PUIS saga : réservation du stock, paiement, compensation), lecture avec contrôle d'objet,
 * annulation, transitions logistiques. Les transactions locales sont courtes et explicites ; les appels aux autres services (stock, paiement) se font HORS transaction.
 */
public interface OrderService {

    /** Un client connecté n'est QUE le client commercial lié à (iss, sub) de son jeton. Jamais un customer_id fourni par le frontend. */
    Optional<Long> linkedCustomerId(Jwt jwt);

    /** Création idempotente (même clé et même corps = même réponse) ; 201 avec Location, 200 si une exécution interrompue est reprise. */
    ResponseEntity<String> create(CreateOrderRequest in, String key, Jwt jwt, String simulate);

    OrderResponse order(long id);

    /** Contrôle d'OBJET : un client ne voit que ses commandes ; celle d'un autre client est « introuvable » (404), pas « interdite ». */
    OrderDetailResponse detail(long id, Jwt jwt);

    OrderPageResponse list(Jwt jwt, String status, OffsetDateTime from, OffsetDateTime to, String sort, int page, int pageSize);

    /** Page de paiement du fournisseur (Stripe, mode test) d'une commande qui attend son paiement. */
    PaymentSessionResponse paymentSession(long id, String platform, Jwt jwt);

    /** Retour de la page de paiement : relit le paiement chez le fournisseur et fait avancer la commande tout de suite. */
    OrderDetailResponse paymentCheck(long id, Jwt jwt);

    /** Annule une commande payée tant que le livreur n'a pas pris le colis (motif obligatoire) ; rejouable, deux demandes simultanées ne remboursent qu'une fois. */
    OrderDetailResponse cancel(long id, CancelOrderRequest in, Jwt jwt);

    /** Transition manuelle de la logistique : PREPARING, SHIPPED ou DELIVERED. */
    OrderResponse transition(long id, String to, Jwt jwt);

    /**
     * Fait avancer la commande (PREPARING, SHIPPED, DELIVERED ou RETURNED) : l'expédition consomme le stock réservé, une seule fois. `inTx` : traitement local exécuté dans la MÊME
     * transaction que le changement de statut ; il n'est pas rejoué si la commande est déjà dans l'état visé.
     */
    OrderResponse advance(long id, String to, String actor, Runnable inTx);

    /** Diagnostic d'exploitation : sagas non terminées. */
    List<Map<String, Object>> openSagas();
}
