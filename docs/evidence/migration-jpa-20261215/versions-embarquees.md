# Versions réellement résolues et embarquées (jars des conteneurs en marche, images construites depuis 4416498)

| Composant | reloop-market-orders-service-1 | reloop-market-stock-service-1 | reloop-market-payment-service-1 |
|---|---|---|---|
| Spring Boot | 4.1.2 | 4.1.2 | 4.1.2 |
| Spring Framework | 7.0.10 | 7.0.10 | 7.0.10 |
| Spring Data JPA | 4.1.2 | 4.1.2 | 4.1.2 |
| Spring Data Commons | 4.1.2 | 4.1.2 | 4.1.2 |
| Hibernate ORM | 7.4.13.Final | 7.4.13.Final | 7.4.13.Final |
| Jakarta Persistence API | 3.2.0 | 3.2.0 | 3.2.0 |
| Pilote PostgreSQL | 42.7.14 | 42.7.14 | 42.7.14 |
| HikariCP | 7.0.2 | 7.0.2 | 7.0.2 |
| Jackson (databind 3) | 3.1.7 | 3.1.7 | 3.1.7 |
| Lombok (présent dans le jar) | 1.18.48 | 1.18.48 | 1.18.48 |

* Déclaré : parent `spring-boot-starter-parent` 4.1.2 (`Backend/services/pom.xml`) ; Spring Cloud 2025.1.2 ; Resilience4j 2.3.0 (orders) ; Java 21 (`<java.version>`). Les versions de Spring Data JPA, Hibernate, Jakarta Persistence, Lombok et du pilote PostgreSQL ne sont PAS écrites dans nos POM : elles viennent du BOM de Spring Boot 4.1.2 (une seule source) ; le tableau ci-dessus est ce qui est réellement dans les jars.
* Exécution : openjdk version "21.0.13.1" 2026-11-17 LTS (image `eclipse-temurin:21-jre`) ; compilation : image `maven:3.9-eclipse-temurin-21` (`release 21`).
* **Lombok** : la bibliothèque est une dépendance de compilation (portée `provided`, processeur d'annotations `${lombok.version}` du parent) ; le tableau montre qu'elle est néanmoins empaquetée dans les trois jars (1.18.48). Elle n'a aucun rôle à l'exécution. Observation, non corrigée : l'exclure (`<excludes>` du plugin Spring Boot) changerait les trois images sans bénéfice fonctionnel, ce qui exigerait de rejouer des passes complètes sans problème identifié.
* Mesuré le 2026-12-15T22:35Z sur les conteneurs `reloop-market-{orders,stock,payment}-service-1` (images orders `a3011df17a2a`, stock `efda23a7354e`, payment `d42b70d8ef18`).
