package com.reloop.payment.dto;

import jakarta.validation.constraints.Pattern;

/** Plateforme du client : décide de la page de retour (adresse web ou lien profond de l'application native). */
public record CheckoutSessionRequest(@Pattern(regexp = "web|native") String platform) {}
