package com.reloop.orders.mail;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;

/** Texte des e-mails clients : langue, montant, lien sans jeton, simulation annoncée. */
class OrderMailsTest {
    private final OrderMails.Order order = new OrderMails.Order(42, 4560, List.of(new OrderMails.Line("Pompe", 2)), "LIV-2026-000042", "Courier A");

    @Test
    void confirmationInFrench() {
        var m = OrderMails.render("ORDER_CONFIRMED", "fr", order, "http://localhost:8081/");
        assertTrue(m.subject().contains("commande 42 est confirmée"));
        assertTrue(m.text().contains("2 × Pompe"));
        assertTrue(m.text().contains("45,60"));
        assertTrue(m.text().contains("http://localhost:8081/order/42"));
        assertTrue(m.text().contains("simulés ou en mode test"));
    }

    @Test
    void pickupInEnglishNamesTheCourierAndTheTicket() {
        var m = OrderMails.render("PARCEL_PICKED_UP", "en", order, "http://localhost:8081");
        assertTrue(m.subject().startsWith("[ReLoop] Your parcel is on its way"));
        assertTrue(m.text().contains("Courier Courier A has picked up your parcel"));
        assertTrue(m.text().contains("LIV-2026-000042"));
        assertFalse(m.text().contains("token"));
    }
}
