# Audit des datasets réels — Fraud Detection Streaming ML

**Statut : COMPLET — fichiers originaux Git LFS récupérés et vérifiés.**

- Repository : `ELMANDOURIHAMZA/Fraude-detection`
- Branche de travail : `claude/fraud-detection-implementation`
- Date de l'audit : 27 novembre 2026
- Méthode : lecture incrémentale par chunks avec pandas, sans modification des CSV originaux.
- Source : les deux objets Git LFS du repository, transférés depuis le runner GitHub Actions puis vérifiés localement.

## 1. Vérification d'intégrité des fichiers

| Dataset | Taille exacte | SHA-256 attendu dans Git LFS | SHA-256 calculé | Résultat |
|---|---:|---|---|---|
| PaySim | 493 534 783 octets | `16910f90577b0d981bf8ff289714510bb89bc71bff7d3f220f024e287e4eea6b` | `16910f90577b0d981bf8ff289714510bb89bc71bff7d3f220f024e287e4eea6b` | Conforme |
| Credit Card Fraud | 150 828 752 octets | `76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89` | `76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89` | Conforme |

Les SHA-256 calculés correspondent exactement aux identifiants des objets Git LFS. Les fichiers analysés sont donc les contenus binaires exacts référencés par le dépôt, et non les pointeurs LFS de 134 octets.

## 2. PaySim — dataset principal

Fichier : `data/raw/PS_20174392719_1491204439457_log.csv`

- Taille : **493 534 783 octets** (environ 470,6 MiB).
- Lignes de données : **6 362 620**.
- Nombre de colonnes : **11**.
- Cible : `isFraud`.
- Valeurs manquantes : **0** sur toutes les colonnes.
- Taux de fraude : **0,129082 %**.
- Ratio légitimes / fraudes : environ **773,70 : 1**.

### En-tête réellement lu

```text
step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,oldbalanceDest,newbalanceDest,isFraud,isFlaggedFraud
```

### Distribution de la cible

| Label | Signification | Transactions | Pourcentage |
|---|---|---:|---:|
| 0 | Légitime | 6 354 407 | 99,870918 % |
| 1 | Fraude | 8 213 | 0,129082 % |
| **Total** | | **6 362 620** | **100 %** |

### Répartition par type de transaction

| Type | Transactions | Pourcentage |
|---|---:|---:|
| PAYMENT | 2 151 495 | 33,8146 % |
| CASH_OUT | 2 237 500 | 35,1663 % |
| CASH_IN | 1 399 284 | 21,9923 % |
| TRANSFER | 532 909 | 8,3756 % |
| DEBIT | 41 432 | 0,6512 % |
| **Total** | **6 362 620** | **100 %** |

### Variables numériques vérifiées

| Variable | Minimum | Maximum | Moyenne |
|---|---:|---:|---:|
| amount | 0,00 | 92 445 516,64 | 179 861,903549 |
| step | 1 | 743 | 243,397246 |

### Implications pour le modèle

- `isFraud` est la cible et ne doit jamais faire partie des prédicteurs.
- `isFlaggedFraud` est un indicateur de règle existant dans la source : il est exclu des features.
- `newbalanceOrig` et `newbalanceDest` sont des valeurs post-transaction et sont exclues des features de scoring en ligne.
- Les colonnes de soldes avant transaction et les identifiants exigent une analyse de disponibilité, de confidentialité et de fuite avant leur utilisation.
- Un split temporel basé sur `step` est nécessaire pour éviter une évaluation aléatoire optimiste.
- Le déséquilibre est extrême : les métriques PR-AUC, Recall, Precision et le coût des faux positifs/négatifs sont prioritaires.

## 3. Credit Card Fraud — benchmark indépendant

Fichier : `data/raw/creditcard.csv`

- Taille : **150 828 752 octets** (environ 143,8 MiB).
- Lignes de données : **284 807**.
- Nombre de colonnes : **31**.
- Cible : `Class`.
- Valeurs manquantes : **0** sur toutes les colonnes.
- Taux de fraude : **0,172749 %**.
- Ratio légitimes / fraudes : environ **577,88 : 1**.

### En-tête réellement lu

```text
Time,V1,V2,V3,V4,V5,V6,V7,V8,V9,V10,V11,V12,V13,V14,V15,V16,V17,V18,V19,V20,V21,V22,V23,V24,V25,V26,V27,V28,Amount,Class
```

### Distribution de la cible

| Label | Signification | Transactions | Pourcentage |
|---|---|---:|---:|
| 0 | Légitime | 284 315 | 99,827251 % |
| 1 | Fraude | 492 | 0,172749 % |
| **Total** | | **284 807** | **100 %** |

### Variables numériques vérifiées

| Variable | Minimum | Maximum | Moyenne |
|---|---:|---:|---:|
| Time | 0 | 172 792 | 94 813,859575 |
| Amount | 0,00 | 25 691,16 | 88,349619 |

### Implications pour le benchmark

- `Class` est la cible et doit être exclue des prédicteurs.
- Les variables `V1` à `V28` sont utilisées comme variables anonymisées fournies par la source.
- `Time` doit permettre une séparation chronologique train/validation/replay.
- Ce dataset reste indépendant de PaySim : aucun mélange des colonnes ou des lignes n'est prévu.

## 4. Méthode de calcul et limites de cet audit

Les deux fichiers ont été ouverts depuis les octets extraits des artefacts GitHub Actions. Les tailles et SHA-256 ont été revérifiés dans l'environnement de travail.

Les comptages, distributions des labels, valeurs manquantes, types PaySim et résumés numériques ont été calculés sur **toutes les lignes**, avec des chunks de 250 000 lignes pour PaySim et 100 000 lignes pour Credit Card Fraud.

Les CSV originaux n'ont pas été modifiés.

Cet audit ne constitue pas encore :
- une analyse complète de toutes les corrélations;
- une détection exhaustive des doublons;
- une validation de toutes les règles métier;
- un entraînement ML;
- une validation du pipeline Kafka/Redpanda.

Ces travaux doivent faire l'objet de tâches séparées et de résultats exécutés.

## 5. Décision de périmètre

1. **PaySim** est le dataset principal du producteur/replay et du futur pipeline streaming.
2. **Credit Card Fraud** est un benchmark ML indépendant.
3. Les deux datasets possèdent leurs propres schémas, transformations et métriques.
4. Les splits finaux seront chronologiques : train, validation, puis replay/holdout.
5. Le seuil de classification sera choisi sur validation et gelé avant l'évaluation finale sur replay.
6. Le rééquilibrage et SMOTE seront appliqués uniquement au jeu d'entraînement.

## 6. Statut

**Les deux datasets originaux ont été récupérés et vérifiés intégralement.** Les nombres de lignes, en-têtes, classes, valeurs manquantes, distributions de type PaySim et résumés numériques ci-dessus sont issus des CSV exacts présents dans le repository GitHub.
