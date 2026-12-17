package com.reloop.orders.repository;

import com.reloop.orders.entity.UserPreferences;
import org.springframework.data.jpa.repository.JpaRepository;

/** Accès aux préférences personnelles, par identité du jeton (émetteur, sujet). */
public interface UserPreferencesRepository extends JpaRepository<UserPreferences, UserPreferences.Id> {
}
