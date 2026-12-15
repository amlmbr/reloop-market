package com.reloop.stock.repository;

import java.util.List;
import java.util.UUID;

import com.reloop.stock.entity.QualityCheck;
import org.springframework.data.jpa.repository.JpaRepository;

/** Contrôles qualité (append-only). */
public interface QualityCheckRepository extends JpaRepository<QualityCheck, Long> {
    List<QualityCheck> findByUnitIdOrderByCheckedAtAscIdAsc(UUID unitId);
}
