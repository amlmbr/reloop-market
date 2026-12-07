package com.reloop.common.dto;

/** Lien hypermédia (HATEOAS) : une ressource à lire ou une action possible depuis la représentation reçue. */
public record Link(String href, String method) {
    public static Link get(String href) { return new Link(href, "GET"); }

    public static Link post(String href) { return new Link(href, "POST"); }

    public static Link put(String href) { return new Link(href, "PUT"); }
}
