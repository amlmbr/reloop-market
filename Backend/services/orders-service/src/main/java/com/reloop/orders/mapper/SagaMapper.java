package com.reloop.orders.mapper;

import java.util.ArrayList;
import java.util.List;

import com.reloop.orders.dto.SagaResponse;
import com.reloop.orders.repository.SagaView;
import com.reloop.orders.service.SagaState;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/** État de saga lu en base (colonne jsonb des étapes) <-> objets du service et de l'API. */
@Component
@RequiredArgsConstructor
public class SagaMapper {
    private final JsonMapper json;

    @SuppressWarnings("unchecked")
    public List<String> steps(String stepsJson) {
        return new ArrayList<String>(json.readValue(stepsJson, List.class));
    }

    public String write(List<String> steps) {
        return json.writeValueAsString(steps);
    }

    public SagaState toState(SagaView v) {
        return new SagaState(v.getId(), v.getOrderId(), v.getState(), steps(v.getStepsCompleted()), v.getReservationId(), v.getPaymentId(), v.getAttemptCount(), v.getCustomerId(),
                v.getTotalCents(), v.getCurrency(), v.getVersion());
    }

    public SagaResponse toResponse(SagaView v) {
        return new SagaResponse(v.getState(), v.getNextAction(), v.getLastError(), v.getAttemptCount(), v.getReservationId(), v.getPaymentId(), steps(v.getStepsCompleted()));
    }
}
