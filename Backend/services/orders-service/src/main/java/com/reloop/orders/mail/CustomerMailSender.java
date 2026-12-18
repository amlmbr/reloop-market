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
import org.springframework.mail.javamail.JavaMailSenderImpl;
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

    // Copie vers une VRAIE boîte (démonstration) : désactivée tant que reloop.mail.real.host est vide. Le serveur de capture reste le transport principal.
    @Value("${reloop.mail.real.host:}")
    private String realHost;
    @Value("${reloop.mail.real.port:587}")
    private int realPort;
    @Value("${reloop.mail.real.user:}")
    private String realUser;
    @Value("${reloop.mail.real.password:}")
    private String realPassword;
    @Value("${reloop.mail.real.starttls:true}")
    private boolean realStartTls;
    @Value("${reloop.mail.real.from:}")
    private String realFrom;
    @Value("${reloop.mail.real.to:}")
    private String realTo;
    @Value("${reloop.mail.real.max-per-hour:20}")
    private int realMaxPerHour;

    private volatile JavaMailSenderImpl realSender;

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
            realCopy(due, rendered, now);
        } catch (MailException e) {
            due.failed(e.getClass().getSimpleName(), now);
            log.warn("commande {} : e-mail {} non envoyé (essai {})", orderId, due.getId().getKind(), due.getAttempts());
        }
    }

    /** Copie vers la boîte réelle : au plus `max-per-hour` par heure, un échec est noté et jamais rejoué en boucle ; l'adresse d'origine est dite dans le message. */
    private void realCopy(CustomerEmail due, OrderMails.Mail rendered, OffsetDateTime now) {
        if (realHost.isBlank() || realTo.isBlank() || due.getRealStatus() != null) return;
        if (emails.realSentSince(now.minusHours(1)) >= realMaxPerHour) {
            due.realCopy("SKIPPED_LIMIT", now);
            return;
        }
        SimpleMailMessage copy = new SimpleMailMessage();
        copy.setFrom(realFrom.isBlank() ? realUser : realFrom);
        copy.setTo(realTo);
        copy.setSubject("[ReLoop démo] " + rendered.subject());
        copy.setText("Message de démonstration. Destinataire d'origine : " + due.getRecipient() + "\n\n" + rendered.text());
        try {
            sender().send(copy);
            due.realCopy("SENT", now);
        } catch (MailException e) {
            due.realCopy("FAILED", now);
            log.warn("commande {} : copie vers la boîte réelle non envoyée ({})", due.getId().getOrderId(), e.getClass().getSimpleName());
        }
    }

    private JavaMailSenderImpl sender() {
        if (realSender == null) {
            JavaMailSenderImpl s = new JavaMailSenderImpl();
            s.setHost(realHost);
            s.setPort(realPort);
            if (!realUser.isBlank()) {
                s.setUsername(realUser);
                s.setPassword(realPassword);
                s.getJavaMailProperties().put("mail.smtp.auth", "true");
            }
            s.getJavaMailProperties().put("mail.smtp.starttls.enable", String.valueOf(realStartTls));
            s.getJavaMailProperties().put("mail.smtp.connectiontimeout", "5000");
            s.getJavaMailProperties().put("mail.smtp.timeout", "8000");
            s.getJavaMailProperties().put("mail.smtp.writetimeout", "8000");
            realSender = s;
        }
        return realSender;
    }

    private static OrderMails.Line line(OrderLineResponse l) {
        return new OrderMails.Line(l.name(), l.quantity());
    }
}
