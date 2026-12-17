package com.reloop.orders.service;

import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.dto.MyProfileRequest;
import com.reloop.orders.dto.PreferencesRequest;
import com.reloop.orders.dto.PreferencesResponse;
import org.springframework.security.oauth2.jwt.Jwt;

/** « Mon compte » : la fiche et les préférences de l'appelant, identifié par son jeton seul. */
public interface AccountService {

    /** 404 si aucun client n'est rattaché à ce compte. */
    CustomerResponse profile(Jwt jwt);

    /** Met à jour les coordonnées, ou crée la fiche d'un particulier (nom et e-mail de contact requis). */
    CustomerResponse saveProfile(MyProfileRequest in, Jwt jwt);

    PreferencesResponse preferences(Jwt jwt);

    PreferencesResponse savePreferences(PreferencesRequest in, Jwt jwt);
}
