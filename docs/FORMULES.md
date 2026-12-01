# Formules et conventions de calcul — CarbonLedger AI

Ce document décrit les calculs exécutés par les moteurs Python. **Aucun calcul
n'est confié au modèle de langage.** L'assistant IA reçoit uniquement des
résultats déjà calculés et les met en forme.

Tous les montants sont exprimés dans la devise de l'entreprise. La devise
d'origine et le taux de conversion sont conservés pour la traçabilité.

---

## 1. Conversions d'unités

Chaque unité appartient à une famille physique. Un facteur d'émission ne peut
être appliqué qu'à une quantité de la même famille.

| Famille | Unités | Référence | Coefficients |
|---|---|---|---|
| Énergie | kWh, MWh, GJ | kWh | 1 ; 1 000 ; 277,7778 |
| Volume | L, m³, gal | L | 1 ; 1 000 ; 3,78541 |
| Masse | kg, t | kg | 1 ; 1 000 |
| Distance | km, 100 km | km | 1 ; 100 |
| Transport | t.km, tonne.km | t.km | 1 ; 1 |
| Personne-distance | passager.km, p.km | passager.km | 1 ; 1 |
| Unité | unité, poste | unité | 1 ; 1 |
| Surface | m² | m² | 1 |
| Temps | heure, jour | heure | 1 ; 24 |

La quantité est d'abord convertie dans l'unité de référence de sa famille :

```
quantité_référence = quantité_saisie × coefficient_unité
```

Le facteur est converti en kgCO₂e par unité de référence :

```
kgCO2e_par_unité_référence = valeur_facteur × coefficient_numérateur / coefficient_dénominateur
```

avec `coefficient_numérateur` : g = 0,001 ; kg = 1 ; t = 1 000.

Exemple : facteur `2,68 kgCO2e/L`, quantité `1 500 L` → `1 500 × 2,68 = 4 020 kgCO₂e`.

---

## 2. Approche physique

```
émissions_kgCO2e = quantité_référence × kgCO2e_par_unité_référence
émissions_tCO2e  = émissions_kgCO2e / 1 000
```

Conditions :

- quantité strictement positive ;
- unité compatible avec le dénominateur du facteur ;
- facteur positif ou nul.

Exemple : `12 000 kWh × 0,68 kgCO2e/kWh = 8 160 kgCO₂e = 8,16 tCO₂e`.

L'approche physique est la méthode de référence : elle relie une consommation
réelle à un facteur documenté.

---

## 3. Approche monétaire

```
émissions_kgCO2e = dépense_en_devise_du_facteur × ratio_monétaire
```

Le ratio est exprimé en `kgCO2e/devise` (par exemple `kgCO2e/MAD`). Si la
devise du facteur diffère de celle du montant, un taux de conversion explicite
est obligatoire :

```
montant_devise_facteur = montant × taux
```

Cette approche est **moins précise** : elle suppose un contenu carbone moyen
par unité monétaire, variable selon les prix, le mix fournisseur et l'inflation.
Elle est signalée comme telle dans l'interface et les rapports. Les résultats
des deux approches ne doivent pas être présentés comme de précision équivalente.

---

## 4. Incertitude

Pour un facteur d'incertitude `u` en pourcentage :

```
borne_basse = max(0 ; émissions × (1 − u/100))
borne_haute = émissions × (1 + u/100)
```

La synthèse cumule les bornes des lignes couvertes. Les lignes sans incertitude
renseignée ne sont pas quantifiées : la fourchette affichée est donc partielle
et doit être lue comme telle.

---

## 5. Qualité des données

```
couverture_facteurs_% = lignes_avec_facteur / lignes_totales × 100
part_physique_%       = lignes_physiques_avec_facteur / lignes_avec_facteur × 100
```

Une ligne sans facteur est enregistrée mais ne contribue pas au total carbone :
le total est un **minorant** tant que ces lignes ne sont pas complétées.

---

## 6. Annualisation

```
mois_analysés = nombre de mois entre le début et la fin de la période (inclus)
dépenses_annualisées  = dépenses_période × 12 / mois_analysés
émissions_annualisées = émissions_période × 12 / mois_analysés
```

Si la période n'est pas renseignée, elle est déduite des dates des opérations.
Une période incomplète peut fausser la comparaison annuelle : l'hypothèse est
affichée dans les rapports.

---

## 7. Coût total de possession (TCO)

Pour une option, sur un horizon `n` et une durée de vie `L` :

```
acquisition      = prix_achat + autres_frais
énergie_annuelle = consommation_kWh_an × prix_kWh
opex_annuel      = énergie_annuelle + maintenance_annuelle + autres_coûts_annuels
remplacements    = max(0 ; arrondi_supérieur(n / L) − 1)
coût_remplacements = remplacements × prix_achat
TCO_non_actualisé = acquisition + opex_annuel × n + coût_remplacements − valeur_résiduelle
coût_annuel_moyen = TCO_non_actualisé / n
```

La valeur résiduelle est déduite en fin d'horizon. Les remplacements sont
comptés aux multiples de la durée de vie.

### TCO actualisé

Les flux de trésorerie sont explicites :

```
flux_0 = −acquisition
flux_t = −opex_annuel
         − prix_achat si t est un multiple de L et t < n
         + valeur_résiduelle si t = n
```

```
TCO_actualisé = − Σ_{t=0}^{n} flux_t / (1 + r)^t
```

avec `r = taux_actualisation_% / 100`.

Le TCO actualisé est toujours dérivé de ces flux : il n'existe qu'une seule
source de calcul, ce qui évite les incohérences entre tableau et graphique.

---

## 8. Indicateurs de rentabilité

```
VAN(r) = Σ_{t=0}^{n} flux_t / (1 + r)^t
TRI    = taux r tel que VAN(r) = 0   (recherche par bissection, None si non calculable)
délai_de_récupération = surcoût_initial / économie_annuelle
                        (uniquement si les deux sont strictement positifs)
ROI_% = gain_total / investissement_initial × 100
coût_d'abattement = Δcoût / (Δémissions_kg / 1 000)
```

Le délai de récupération n'est pas calculé lorsque l'économie annuelle est
nulle ou négative : aucun chiffre n'est inventé pour « compléter » le tableau.
Le coût d'abattement est `None` si les émissions évitées sont nulles.

---

## 9. Comparaison d'options

```
ΔTCO_option = TCO_option − TCO_minimum
Δcarbone_option = émissions_option − émissions_minimum
```

Le comparateur affiche le TCO le plus bas et les émissions les plus faibles,
mais **ne désigne pas automatiquement une option gagnante** : le choix dépend
du prix, des émissions, de la durée de vie, du financement et des objectifs.

Émissions d'une option :

```
émissions_usage = émissions_usage_annuelles × n
émissions_fabrication = émissions_fabrication_déclarées × (1 + remplacements)
émissions_totales = émissions_usage + émissions_fabrication
```

Les émissions de fabrication ne sont pas extrapolées au-delà de la valeur
déclarée. Si elles sont à zéro, le total est incomplet et signalé.

---

## 10. Scénarios

Les scénarios sont des hypothèses explicites, pas des prévisions. Les
pourcentages s'appliquent à la base annuelle.

```
prix_énergie      = 1 + variation_prix_électricité / 100
prix_carburant    = 1 + variation_prix_carburants / 100
volume            = 1 + variation_volume_production / 100
consommation      = 1 + variation_consommation_énergétique / 100
prix_matières     = 1 + variation_prix_matières / 100
facteur_émission  = 1 + variation_facteurs_émission / 100

coût_énergie      = base_énergie × prix_énergie × volume × consommation
coût_carburant    = base_carburant × prix_carburant × volume × consommation
coût_matières     = base_matières × prix_matières × volume
coût_transport    = base_transport × prix_carburant × volume
coût_autres       = base_autres × volume
coût_total        = somme des coûts

émissions_énergie    = base_énergie × volume × consommation × facteur_émission
émissions_carburant  = base_carburant × volume × consommation × facteur_émission
émissions_transport  = base_transport × volume × facteur_émission
émissions_autres     = base_autres × volume × facteur_émission

coût_carbone   = émissions_totales × durée / 1 000 × prix_interne_carbone
coût_complet   = coût_total × durée + coût_carbone
écart_coût     = coût_complet − coût_base × durée
écart_émissions = émissions_totales × durée − émissions_base × durée
```

Le prix interne du carbone s'ajoute au coût mais **ne modifie pas les émissions
physiques**. Les résultats sont déterministes et reproductibles.

---

## 11. Écarts de performance

```
écart_absolu  = réalisation − prévision
écart_relatif = écart_absolu / |prévision| × 100   (None si prévision = 0)
```

Sens de lecture :

- coût ou émission : réalisation > prévision → **défavorable** ;
- économie : réalisation < prévision → **défavorable**.

Un écart favorable n'est pas nécessairement un bon résultat : il peut provenir
d'une sous-activité ou d'une donnée incomplète.

---

## 12. Limites générales

- Les facteurs d'émission sont documentés mais entachés d'incertitude ; ils
  doivent être vérifiés dans l'édition en cours de la source avant tout usage
  réglementaire.
- Les facteurs monétaires sont des ordres de grandeur, marqués « Faible ».
- Le total carbone ne couvre pas nécessairement le cycle de vie complet.
- Les économies et réductions du plan d'action sont des estimations, jamais des
  garanties.
- Les calculs ne tiennent compte ni de la fiscalité, ni du financement, ni de
  l'inflation, sauf hypothèse explicite dans un scénario.
- L'application ne produit ni audit ni conseil financier personnalisé.
