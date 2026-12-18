package com.reloop.orders.mail;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;

import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.entity.CustomerEmail;
import com.reloop.orders.repository.CustomerEmailRepository;
import com.reloop.orders.repository.DeliveryRepository;
import com.reloop.orders.repository.OrderItemRepository;
import com.reloop.orders.repository.OrderRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.MailException;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/** Envoie les e-mails en attente. Un serveur d'envoi arrêté ne bloque ni les commandes ni les livraisons : l'e-mail reste en file. */
@Slf4j
@Component
@RequiredArgsConstructor
public class CustomerMailSender {
    private final CustomerEmailRepository emails;
    private final OrderRepository orders;
    private final OrderItemRepository items;
    private final DeliveryRepository deliveries;
    private final JavaMailSender mail;
    private final TransactionTemplate tx;

    @Value("${reloop.mail.from}")
    private String from;

    @Value("${reloop.mail.shop-url}")
    private String shopUrl;

    @Scheduled(fixedDelayString = "${reloop.mail.delay-ms:5000}", initialDelayString = "${reloop.mail.delay-ms:5000}")
    public void flush() {
        tx.executeWithoutResult(st -> emails.lockDue(10).forEach(this::send));
    }

    private void send(CustomerEmail due) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        long orderId = due.getId().getOrderId();
        var delivery = deliveries.findResponseByOrder(orderId).orElse(null);
        var lines = items.linesOf(orderId).stream().map(CustomerMailSender::line).toList();
        var order = new OrderMails.Order(orderId, orders.findById(orderId).orElseThrow().getTotalCents(), lines,
                delivery == null ? null : delivery.ticketNumber(), delivery == null ? null : delivery.courierName());
        OrderMails.Mail rendered = OrderMails.render(due.getId().getKind(), due.getLanguage(), order, shopUrl);
        SimpleMailMessage message = new SimpleMailMessage();
        message.setFrom(from);
        message.setTo(due.getRecipient());
        message.setSubject(rendered.subject());
        message.setText(rendered.text());
        try {
            mail.send(message);
            due.sent(now);
        } catch (MailException e) {
            due.failed(e.getClass().getSimpleName(), now);
            log.warn("commande {} : e-mail {} non envoyé (essai {})", orderId, due.getId().getKind(), due.getAttempts());
        }
    }

    private static OrderMails.Line line(OrderLineResponse l) {
        return new OrderMails.Line(l.name(), l.quantity());
    }
}
