package com.reloop.stock.repository;

import java.util.List;
import java.util.UUID;

import com.reloop.stock.entity.UnitEvent;
import org.springframework.data.jpa.repository.JpaRepository;

/** Historique des exemplaires (append-only). */
public interface UnitEventRepository extends JpaRepository<UnitEvent, Long> {
    List<UnitEvent> findByUnitIdOrderByOccurredAtAscIdAsc(UUID unitId);
}
