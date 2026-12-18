package com.reloop.orders.mail;

import java.util.List;
import java.util.Locale;

/** Texte des e-mails clients (pur, testé par OrderMailsTest). Aucun jeton dans le lien : la boutique redemande la connexion. */
public final class OrderMails {
    public record Line(String name, int quantity) {}

    public record Order(long id, long totalCents, List<Line> lines, String ticket, String courier) {}

    public record Mail(String subject, String text) {}

    private OrderMails() {}

    public static Mail render(String kind, String language, Order o, String shopUrl) {
        boolean en = "en".equals(language);
        String link = shopUrl.replaceAll("/+$", "") + "/order/" + o.id();
        StringBuilder items = new StringBuilder();
        for (Line l : o.lines()) items.append("  - ").append(l.quantity()).append(" × ").append(l.name()).append('\n');
        String footer = en ? "\nAutomatic message from ReLoop Market (demonstration platform: payments are simulated or in test mode)."
                : "\nMessage automatique ReLoop Market (plateforme de démonstration : paiements simulés ou en mode test).";
        if ("PARCEL_PICKED_UP".equals(kind)) {
            String who = o.courier() == null ? (en ? "The courier" : "Le livreur") : (en ? "Courier " : "Le livreur ") + o.courier();
            return new Mail(en ? "[ReLoop] Your parcel is on its way · order " + o.id() : "[ReLoop] Votre colis est en route · commande " + o.id(),
                    (en ? "Hello,\n\n" + who + " has picked up your parcel and is heading your way.\n" : "Bonjour,\n\n" + who + " a pris en charge votre colis et vient vers vous.\n")
                            + (o.ticket() == null ? "" : (en ? "Delivery ticket: " : "Ticket de livraison : ") + o.ticket() + "\n")
                            + (en ? "\nFollow it on the map (sign-in required): " : "\nSuivez-le sur la carte (connexion requise) : ") + link + "\n" + footer);
        }
        return new Mail(en ? "[ReLoop] Your order " + o.id() + " is confirmed" : "[ReLoop] Votre commande " + o.id() + " est confirmée",
                (en ? "Hello,\n\nYour order has been placed successfully.\n\n" : "Bonjour,\n\nVotre commande a bien été passée.\n\n")
                        + items
                        + (en ? "Total: " : "Total : ") + money(o.totalCents(), en) + "\n"
                        + (en ? "\nTrack your order (sign-in required): " : "\nSuivre ma commande (connexion requise) : ") + link + "\n" + footer);
    }

    private static String money(long cents, boolean en) {
        return en ? String.format(Locale.UK, "€%,.2f", cents / 100.0) : String.format(Locale.FRANCE, "%,.2f €", cents / 100.0);
    }
}
