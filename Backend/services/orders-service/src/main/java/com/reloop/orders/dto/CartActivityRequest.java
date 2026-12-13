package com.reloop.orders.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.List;

/**
 * État du panier du client à cet instant (ADR-039). Les lignes sont les mêmes que celles d'une commande (référence et quantité, aucun prix) ;
 * une liste vide signifie « panier vidé ». Le client n'est jamais fourni : il se déduit du jeton.
 */
public record CartActivityRequest(@NotNull @Size(max = 50) @Valid List<OrderLineRequest> items) {}
