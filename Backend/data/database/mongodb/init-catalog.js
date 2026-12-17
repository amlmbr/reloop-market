// ReLoop Market - initialisation MongoDB du catalogue (idempotente).
// Exécuté par mongosh avec le compte root, uniquement par le job `mongo-init`.
// Secrets lus depuis l'environnement (process.env), jamais depuis le dépôt.
//
// - base `reloop_catalog`, collections `catalog`, `counters`, `referentials` (secteurs, catégories, natures) et `media` (bibliothèque d'images)
// - validateur JSON Schema (validationLevel strict, validationAction error)
// - index (unicité product_id et sku, texte, filtres)
// - deux utilisateurs : catalog_owner (init/seed/migrations) et catalog_svc (exécution, rôle personnalisé limité)
// - compteur atomique `product_id` ; ne descend jamais sous le plus grand product_id existant

const DB = 'reloop_catalog';
const ownerPwd = process.env.MONGO_CATALOG_OWNER_PASSWORD;
const svcPwd = process.env.MONGO_CATALOG_SVC_PASSWORD;
if (!ownerPwd || !svcPwd) {
  print('ERREUR : MONGO_CATALOG_OWNER_PASSWORD / MONGO_CATALOG_SVC_PASSWORD manquants. Lancez scripts/setup.py.');
  quit(3);
}

const cdb = db.getSiblingDB(DB);
const admin = db.getSiblingDB('admin');

// --- Validateur -------------------------------------------------------------------------------
const int = ['int', 'long'];
const str = { bsonType: 'string', minLength: 1 };
// Code de référentiel : la liste des valeurs est une DONNÉE (collection `referentials`), le schéma ne contrôle que la forme.
const code = { bsonType: 'string', pattern: '^[a-z][a-z0-9_]{1,39}$' };
const knownCategories = ['pump', 'electronic_board', 'motor', 'sensor', 'accessory'];

const attributeBranches = [
  { cat: 'pump',             req: ['voltage', 'flow_rate', 'pressure', 'dimensions'] },
  { cat: 'electronic_board', req: ['manufacturer_reference', 'connectors', 'revision'] },
  { cat: 'motor',            req: ['voltage', 'power_w', 'rotation_speed_rpm'] },
  { cat: 'sensor',           req: ['measurement_type', 'range', 'power_supply'] },
  { cat: 'accessory',        req: ['accessory_type'] },
].map(b => ({
  properties: {
    category: { enum: [b.cat] },
    attributes: { bsonType: 'object', required: b.req },
  },
}));
// Catégorie ajoutée au référentiel : aucun attribut obligatoire.
attributeBranches.push({ properties: { category: { not: { enum: knownCategories } } } });

const catalogValidator = {
  $jsonSchema: {
    bsonType: 'object',
    additionalProperties: false,
    required: ['_id', 'product_id', 'sku', 'name', 'category', 'description', 'tags', 'price_cents',
               'currency', 'status', 'lifecycle', 'attributes', 'images', 'documents',
               'created_at', 'updated_at', 'version'],
    properties: {
      _id: { bsonType: 'objectId' },
      product_id: { bsonType: int, minimum: 1 },
      sku: { bsonType: 'string', pattern: '^[A-Z0-9][A-Z0-9-]{2,63}$' },
      name: { bsonType: 'string', minLength: 1, maxLength: 200 },
      category: code,
      nature: code,
      images_curated: { bsonType: 'bool' },      // images choisies au back-office : le réensemencement ne les touche plus
      description: { bsonType: 'string', maxLength: 5000 },
      tags: { bsonType: 'array', uniqueItems: true, items: str },
      price_cents: { bsonType: int, minimum: 0 },
      currency: { enum: ['EUR'] },
      status: { enum: ['active', 'inactive'] },
      lifecycle: { enum: ['draft', 'published'] },
      condition: { enum: ['refurbished', 'reused_tested', 'new_surplus', 'used'] },
      // Descripteurs commerciaux facultatifs (ajoutés le 2026-11-20, rétrocompatibles) : le même modèle décrit plusieurs secteurs.
      sector: code,
      equipment_family: { bsonType: 'string', maxLength: 120 },
      brand: { bsonType: 'string', maxLength: 80 },
      manufacturer_ref: { bsonType: 'string', maxLength: 80 },
      attributes: { bsonType: 'object' },
      compatibility: {
        bsonType: 'array',
        items: {
          bsonType: 'object',
          required: ['equipment_model', 'validated'],
          properties: {
            equipment_model: str,
            validated: { bsonType: 'bool' },
            source: { bsonType: 'string' },
            verified_at: { bsonType: 'date' },
          },
        },
      },
      images: {
        bsonType: 'array',
        items: {
          bsonType: 'object',
          required: ['path', 'is_placeholder'],
          properties: {
            path: str, alt: { bsonType: 'string' }, source: { bsonType: 'string' },
            license: { bsonType: 'string' }, is_placeholder: { bsonType: 'bool' },
          },
        },
      },
      documents: {
        bsonType: 'array',
        items: {
          bsonType: 'object',
          required: ['path', 'title'],
          properties: { path: str, title: str, doc_type: { bsonType: 'string' }, source: { bsonType: 'string' } },
        },
      },
      published_at: { bsonType: ['date', 'null'] },   // première publication ; non nul => jamais supprimable
      archived_at: { bsonType: ['date', 'null'] },
      created_at: { bsonType: 'date' },
      updated_at: { bsonType: 'date' },
      indexed_at: { bsonType: ['date', 'null'] },
      version: { bsonType: int, minimum: 1 },
      is_synthetic: { bsonType: 'bool' },
    },
    // Attributs obligatoires selon la catégorie.
    anyOf: attributeBranches,
  },
};

const countersValidator = {
  $jsonSchema: {
    bsonType: 'object',
    additionalProperties: false,
    required: ['_id', 'seq'],
    properties: { _id: { bsonType: 'string' }, seq: { bsonType: 'long', minimum: 0 } },
  },
};

function ensureCollection(name, validator) {
  const exists = cdb.getCollectionNames().includes(name);
  if (!exists) {
    cdb.createCollection(name, { validator, validationLevel: 'strict', validationAction: 'error' });
    print(`collection ${name} créée`);
  } else {
    cdb.runCommand({ collMod: name, validator, validationLevel: 'strict', validationAction: 'error' });
    print(`collection ${name} : validateur mis à jour`);
  }
}
ensureCollection('catalog', catalogValidator);
ensureCollection('counters', countersValidator);
ensureCollection('referentials', {
  $jsonSchema: {
    bsonType: 'object', additionalProperties: false, required: ['_id', 'kind', 'code', 'label', 'priority', 'active'],
    properties: { _id: { bsonType: 'string' }, kind: { enum: ['sector', 'category', 'nature'] }, code, label: str, label_en: { bsonType: 'string' }, priority: { bsonType: int }, active: { bsonType: 'bool' } },
  },
});
ensureCollection('media', {
  $jsonSchema: {
    bsonType: 'object', required: ['_id', 'path', 'title', 'alt', 'representation', 'license', 'credit', 'origin', 'created_at'],
    properties: {
      _id: { bsonType: 'string' }, path: str, title: str, description: { bsonType: 'string' }, alt: str,
      representation: { enum: ['instance', 'model', 'family'] }, license: str, credit: str, source: { bsonType: 'string' }, author: { bsonType: 'string' },
      sectors: { bsonType: 'array', items: code }, categories: { bsonType: 'array', items: code }, manufacturer: { bsonType: 'string' }, model: { bsonType: 'string' },
      rights_declared: { bsonType: 'bool' }, origin: { enum: ['seed', 'upload'] }, uploaded_by: { bsonType: 'string' },
      width: { bsonType: int }, height: { bsonType: int }, created_at: { bsonType: 'date' }, updated_at: { bsonType: 'date' },
    },
  },
});

// --- Index ------------------------------------------------------------------------------------
const cat = cdb.getCollection('catalog');
cat.createIndex({ product_id: 1 }, { name: 'product_id_unique', unique: true });
cat.createIndex({ sku: 1 }, { name: 'sku_unique', unique: true });
// Recherche plein texte (liste catalogue) ; langue française, le nom pèse plus que la description.
cat.createIndex({ name: 'text', description: 'text' },
  { name: 'text_name_description', weights: { name: 10, description: 1 }, default_language: 'french' });
// Liste filtrée par catégorie/état, triée par nom.
cat.createIndex({ category: 1, status: 1, lifecycle: 1, name: 1 }, { name: 'category_status_lifecycle_name' });
// Filtre/tri par prix sur le catalogue actif.
cat.createIndex({ status: 1, price_cents: 1 }, { name: 'status_price' });
cat.createIndex({ tags: 1 }, { name: 'tags' });
// Filtre par secteur (tableau de gestion et catalogue client) et recherche par référence fabricant.
cat.createIndex({ sector: 1, category: 1, status: 1, name: 1 }, { name: 'sector_category_status_name' });
cat.createIndex({ manufacturer_ref: 1 }, { name: 'manufacturer_ref', sparse: true });
cat.createIndex({ brand: 1 }, { name: 'brand', sparse: true });
cat.createIndex({ 'images.library_id': 1 }, { name: 'images_library_id', sparse: true });
const media = cdb.getCollection('media');
// MongoDB n'indexe pas deux tableaux dans un même index composé : un index par tableau.
if (media.getIndexes().some(i => i.name === 'media_filters')) media.dropIndex('media_filters');
media.createIndex({ sectors: 1, representation: 1 }, { name: 'media_sectors' });
media.createIndex({ categories: 1, representation: 1 }, { name: 'media_categories' });
media.createIndex({ created_at: -1 }, { name: 'media_recent' });

// --- Rôle et utilisateurs ---------------------------------------------------------------------
// Rôle d'exécution : lecture/écriture de documents uniquement. Pas de création/suppression de
// collection, pas de création d'index, pas d'autre base.
const roleName = 'reloop_catalog_app';
const roleDef = {
  privileges: [
    { resource: { db: DB, collection: 'catalog' },  actions: ['find', 'insert', 'update', 'remove'] },
    { resource: { db: DB, collection: 'counters' }, actions: ['find', 'insert', 'update'] },
    { resource: { db: DB, collection: 'referentials' }, actions: ['find', 'insert', 'update'] },
    { resource: { db: DB, collection: 'media' }, actions: ['find', 'insert', 'update', 'remove'] },
  ],
  roles: [],
};
if (cdb.getRole(roleName)) {
  cdb.updateRole(roleName, roleDef);
} else {
  cdb.createRole({ role: roleName, ...roleDef });
}

function upsertUser(name, pwd, roles) {
  if (cdb.getUser(name)) {
    cdb.updateUser(name, { pwd, roles });
  } else {
    cdb.createUser({ user: name, pwd, roles });
  }
}
upsertUser('catalog_owner', ownerPwd, [{ role: 'dbOwner', db: DB }]);
upsertUser('catalog_svc', svcPwd, [{ role: roleName, db: DB }]);

// --- Compteur product_id ------------------------------------------------------------------------
// Initialisé à max(product_id) existant (0 si vide). $max rend l'opération monotone et rejouable :
// un identifiant déjà attribué n'est jamais réutilisé, les trous de séquence sont acceptables.
const top = cat.find({}, { product_id: 1 }).sort({ product_id: -1 }).limit(1).toArray();
const maxExisting = top.length ? top[0].product_id : 0;
cdb.getCollection('counters').updateOne(
  { _id: 'product_id' },
  { $max: { seq: NumberLong(maxExisting) } },
  { upsert: true });

print('init-catalog.js terminé : compteur product_id >= ' + maxExisting);
