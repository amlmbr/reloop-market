package com.reloop.common.dto;

import java.net.URI;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonProperty;
import org.springframework.http.ResponseEntity;

/**
 * Représentation qui porte ses liens ({@code _links}). Les liens décrivent ce que l'ÉTAT de la ressource permet ; les droits restent
 * vérifiés par le serveur à l'appel (un lien présent n'est pas une autorisation).
 */
public interface Linked {
    @JsonProperty("_links")
    Map<String, Link> links();

    default String selfHref() { return links().get("self").href(); }

    /** 201 avec l'en-tête Location de la ressource créée. */
    static <T extends Linked> ResponseEntity<T> created(T body) {
        return ResponseEntity.created(URI.create(body.selfHref())).body(body);
    }
}
