package com.reloop.orders.repository;

import com.reloop.orders.entity.CourierPosition;
import org.springframework.data.jpa.repository.JpaRepository;

/** Dernière position par envoi. */
public interface CourierPositionRepository extends JpaRepository<CourierPosition, Long> {
}
