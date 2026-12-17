package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import java.time.OffsetDateTime;

/** Choix personnel : la date du choix (facultative) permet de départager l'appareil et le compte ; absente, c'est maintenant. */
public record PreferencesRequest(@NotNull @Pattern(regexp = "fr|en") String language, @Pattern(regexp = "light|dark|system") String theme, OffsetDateTime chosenAt) {}
