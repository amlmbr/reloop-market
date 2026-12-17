package com.reloop.orders.controller;

import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.dto.MyProfileRequest;
import com.reloop.orders.dto.PreferencesRequest;
import com.reloop.orders.dto.PreferencesResponse;
import com.reloop.orders.service.AccountService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** API REST /v1/customers/me : la fiche et les préférences de l'appelant. Aucun identifiant n'est accepté du client. */
@RestController
@RequiredArgsConstructor
@RequestMapping("/v1/customers/me")
public class AccountController {
    private final AccountService account;

    @GetMapping
    @PreAuthorize("hasRole('customer')")
    public CustomerResponse profile(@AuthenticationPrincipal Jwt jwt) {
        return account.profile(jwt);
    }

    @PutMapping
    @PreAuthorize("hasRole('customer')")
    public CustomerResponse saveProfile(@Valid @RequestBody MyProfileRequest in, @AuthenticationPrincipal Jwt jwt) {
        return account.saveProfile(in, jwt);
    }

    @GetMapping("/preferences")
    @PreAuthorize("isAuthenticated()")
    public PreferencesResponse preferences(@AuthenticationPrincipal Jwt jwt) {
        return account.preferences(jwt);
    }

    @PutMapping("/preferences")
    @PreAuthorize("isAuthenticated()")
    public PreferencesResponse savePreferences(@Valid @RequestBody PreferencesRequest in, @AuthenticationPrincipal Jwt jwt) {
        return account.savePreferences(in, jwt);
    }
}
