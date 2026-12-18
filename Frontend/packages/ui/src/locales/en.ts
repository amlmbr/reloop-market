/** Dictionnaire anglais de l'interface : phrase française du code → anglais. Rédigé par l'assistant de développement, NON relu par un traducteur. */
import { ACCOUNT, ACCOUNT_PATTERNS } from './en-account';
import { ADMIN, ADMIN_PATTERNS } from './en-admin';
import { COMMON, COMMON_PATTERNS } from './en-common';
import { COMPOSED, COMPOSED_PATTERNS } from './en-composed';
import { REPAIRERS, REPAIRERS_PATTERNS } from './en-repairers';
import { SHOP, SHOP_PATTERNS } from './en-shop';
import { compile, type Pattern } from './templates';

export const EN: Record<string, string> = { ...ADMIN, ...COMMON, ...SHOP, ...ACCOUNT, ...COMPOSED, ...REPAIRERS };
export const EN_PATTERNS: Pattern[] = compile([...ADMIN_PATTERNS, ...COMMON_PATTERNS, ...SHOP_PATTERNS, ...ACCOUNT_PATTERNS, ...COMPOSED_PATTERNS, ...REPAIRERS_PATTERNS], EN);
