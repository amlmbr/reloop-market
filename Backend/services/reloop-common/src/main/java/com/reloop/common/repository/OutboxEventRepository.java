package com.reloop.common.repository;

import java.util.UUID;

import com.reloop.common.entity.OutboxEvent;
import org.springframework.data.jpa.repository.JpaRepository;

/** Écriture de l'outbox transactionnelle (insertion seulement ; la lecture et la publication sont faites par le relais). */
public interface OutboxEventRepository extends JpaRepository<OutboxEvent, UUID> {
}
