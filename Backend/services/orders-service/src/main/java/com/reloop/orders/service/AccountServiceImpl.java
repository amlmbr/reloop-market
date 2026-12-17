package com.reloop.orders.service;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CustomerResponse;
import com.reloop.orders.dto.MyProfileRequest;
import com.reloop.orders.dto.PreferencesRequest;
import com.reloop.orders.dto.PreferencesResponse;
import com.reloop.orders.entity.Customer;
import com.reloop.orders.entity.UserPreferences;
import com.reloop.orders.mapper.CustomerMapper;
import com.reloop.orders.repository.CustomerRepository;
import com.reloop.orders.repository.UserPreferencesRepository;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Fiche client et préférences du compte connecté ; l'identité, les rôles et le rattachement viennent du jeton, jamais du corps de la requête. */
@Service
@RequiredArgsConstructor
public class AccountServiceImpl implements AccountService {
    private final CustomerRepository customers;
    private final UserPreferencesRepository preferences;

    @Override
    @Transactional(readOnly = true)
    public CustomerResponse profile(Jwt jwt) {
        return mine(jwt).map(CustomerMapper::toResponse).orElseThrow(() -> new ApiException(404, "CUSTOMER_NOT_LINKED", "aucune fiche client n'est associée à ce compte"));
    }

    @Override
    @Transactional
    public CustomerResponse saveProfile(MyProfileRequest in, Jwt jwt) {
        Customer customer = mine(jwt).orElse(null);
        if (customer == null) {
            if (blank(in.name()) || blank(in.email())) throw new ApiException(422, "VALIDATION_ERROR", "name et email sont requis pour créer la fiche");
            customer = Customer.selfRegistered(in.name().trim(), in.email().trim().toLowerCase(), jwt.getIssuer().toString(), jwt.getSubject());
        } else if (!blank(in.email()) && !in.email().trim().equalsIgnoreCase(customer.getEmail()) || !blank(in.name()) && !in.name().trim().equals(customer.getCompanyName())) {
            throw new ApiException(422, "READ_ONLY_FIELD", "le nom (ou l'entreprise) et l'e-mail ne se modifient pas ici");
        }
        // Champ absent : valeur conservée (un corps partiel ou vide n'efface rien). Champ envoyé vide : effacé.
        customer.updateContact(keep(in.contactName(), customer.getContactName()), keep(in.phone(), customer.getPhone()), keep(in.addressLine1(), customer.getAddressLine1()),
                keep(in.postalCode(), customer.getPostalCode()), keep(in.city(), customer.getCity()),
                blank(in.countryCode()) ? customer.getCountryCode() : in.countryCode().trim().toUpperCase());
        try {
            return CustomerMapper.toResponse(customers.saveAndFlush(customer));
        } catch (DataIntegrityViolationException e) {       // e-mail déjà utilisé, ou création simultanée de la même fiche : message qui ne confirme pas l'existence d'un tiers
            throw new ApiException(409, "PROFILE_CONFLICT", "la fiche n'a pas pu être enregistrée : vérifiez l'e-mail de contact puis réessayez");
        }
    }

    @Override
    @Transactional(readOnly = true)
    public PreferencesResponse preferences(Jwt jwt) {
        return preferences.findById(key(jwt)).map(p -> new PreferencesResponse(p.getLanguage(), p.getTheme(), p.getUpdatedAt()))
                .orElseGet(() -> new PreferencesResponse(null, null, null));
    }

    @Override
    @Transactional
    public PreferencesResponse savePreferences(PreferencesRequest in, Jwt jwt) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        OffsetDateTime chosen = in.chosenAt() == null || in.chosenAt().isAfter(now) ? now : in.chosenAt();       // une date future ne bloque pas les choix suivants
        UserPreferences current = preferences.findById(key(jwt)).orElse(null);
        if (current != null && current.getUpdatedAt().isAfter(chosen)) {                                         // le choix le plus récent gagne
            return new PreferencesResponse(current.getLanguage(), current.getTheme(), current.getUpdatedAt());
        }
        String theme = in.theme() != null ? in.theme() : current != null ? current.getTheme() : "system";
        UserPreferences saved = preferences.save(new UserPreferences(key(jwt), in.language(), theme, chosen));
        return new PreferencesResponse(saved.getLanguage(), saved.getTheme(), saved.getUpdatedAt());
    }

    private java.util.Optional<Customer> mine(Jwt jwt) {
        return customers.findByAuthIssuerAndAuthSubject(jwt.getIssuer().toString(), jwt.getSubject());
    }

    private static UserPreferences.Id key(Jwt jwt) {
        return new UserPreferences.Id(jwt.getIssuer().toString(), jwt.getSubject());
    }

    private static boolean blank(String s) {
        return s == null || s.isBlank();
    }

    private static String keep(String sent, String current) {
        return sent == null ? current : trimmed(sent);
    }

    private static String trimmed(String s) {
        return blank(s) ? null : s.trim();
    }
}
