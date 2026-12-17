-- Corrige V5 : la fonction du déclencheur résout « customers » dans le chemin de recherche de l'appelant ; on fixe le sien (constaté : échec pour un rôle dont le chemin ne contient pas « orders »).
ALTER FUNCTION company_member_single_company() SET search_path = orders, pg_temp;
