import type {ComplianceCheckId, UiLocale} from '../types/translator';

export interface UiDictionary {
  appName: string;
  sidebarDescription: string;
  sidebarConstraintsLink: string;
  sidebarDemoReset: string;
  whitelistTitle: string;
  mainTitle: string;
  generateButton: string;
  generatingButton: string;
  gherkinLabel: string;
  openapiLabel: string;
  linesUnit: string;
  clearLabel: string;
  validSpec: string;
  invalidSpec: string;
  constraintsTitle: string;
  constraintsStrictLabel: string;
  constraintsStrictOn: string;
  constraintsStrictOff: string;
  constraintsBaseUrlLabel: string;
  constraintsSchemaCheckLabel: string;
  constraintsSchemaCheckOn: string;
  constraintsSchemaCheckOff: string;
  constraintsModelLabel: string;
  constraintsModelPlaceholder: string;
  constraintsCustomRulesLabel: string;
  constraintsCustomRulesPlaceholder: string;
  constraintsReset: string;
  resultsTitle: string;
  tabRobot: string;
  tabJson: string;
  tabDiagnostics: string;
  tabTechnical: string;
  copyLabel: string;
  copiedLabel: string;
  downloadRobot: string;
  downloadJson: string;
  stateIdleTitle: string;
  stateIdleDesc: string;
  stateLoadingTitle: string;
  stateTranslated: string;
  stateNotTranslated: string;
  stateErrorTitle: string;
  compliancePartialBanner: string;
  importedLibrariesLabel: string;
  usedKeywordsLabel: string;
  noLibrariesLabel: string;
  noKeywordsLabel: string;
  noRobotCodeTitle: string;
  noRobotCodeDesc: string;
  assumptionsTitle: string;
  noAssumptions: string;
  unsupportedReasonTitle: string;
  identifiedOperationTitle: string;
  noOperationIdentified: string;
  complianceTitle: string;
  complianceDisclaimer: string;
  summaryExecuted: string;
  summaryNotExecuted: string;
  summaryPartial: string;
  summaryFailed: string;
  execStatusExecuted: string;
  execStatusNotExecuted: string;
  coverageFull: string;
  coveragePartial: string;
  outcomePassed: string;
  outcomeFailed: string;
  outcomeIndeterminate: string;
  outcomeNotRun: string;
  severityError: string;
  severityWarning: string;
  severityInfo: string;
  techModelLabel: string;
  techStatusLabel: string;
  techLibsLabel: string;
  techConstraintsLabel: string;
  techCommErrorLabel: string;
  noCommError: string;
  dismissLabel: string;
  validationAcceptedLabel: string;
  validationRejectedLabel: string;
  validationNotEvaluatedLabel: string;
  anomaliesSectionTitle: string;
  anomaliesFilterAll: string;
  anomaliesFilterCritical: string;
  anomaliesFilterMajor: string;
  anomaliesFilterMinor: string;
  anomaliesFilterInfoWarning: string;
  anomaliesEmptyAll: string;
  anomaliesEmptyCategory: string;
  anomaliesEmptyFiltered: string;
  anomalyCatCriticalTitle: string;
  anomalyCatCriticalDesc: string;
  anomalyCatMajorTitle: string;
  anomalyCatMajorDesc: string;
  anomalyCatMinorTitle: string;
  anomalyCatMinorDesc: string;
  anomalyCatInfoTitle: string;
  anomalyCatInfoDesc: string;
  anomalyNatureBlocking: string;
  anomalyNatureWarning: string;
  anomalyNatureInfo: string;
  anomalyDetailTitle: string;
  anomalyDetailId: string;
  anomalyDetailSeverity: string;
  anomalyDetailNature: string;
  anomalyDetailOrigin: string;
  anomalyDetailRule: string;
  anomalyDetailFileLine: string;
  anomalyDetailSnippet: string;
  anomalyDetailRecommendation: string;
  anomalyDetailCheckState: string;
  anomalyCloseDetail: string;
  anomalyLineLabel: string;
  anomalyNoLineLabel: string;
  anomalyViewDetailsHint: string;
  checkNames: Record<ComplianceCheckId, {title: string; limitation: string | null}>;
}

export const TRANSLATIONS: Record<UiLocale, UiDictionary> = {
  fr: {
    appName: 'Spec2Robot Studio',
    sidebarDescription:
      'Atelier de prototypage du sous-agent Traducteur KEREVAL (Gherkin + OpenAPI vers Robot Framework).',
    sidebarConstraintsLink: 'Contraintes KEREVAL',
    sidebarDemoReset: 'Recharger l’exemple initial',
    whitelistTitle: 'Liste blanche KEREVAL',
    mainTitle: 'Gherkin to Robot Framework',
    generateButton: 'Générer les tests',
    generatingButton: 'Génération en cours...',
    gherkinLabel: 'Scénario Gherkin',
    openapiLabel: 'Spécification OpenAPI (YAML / JSON)',
    linesUnit: 'lignes',
    clearLabel: 'Effacer',
    validSpec: 'OpenAPI 3.x valide',
    invalidSpec: 'Erreur de format',
    constraintsTitle: 'Contraintes KEREVAL',
    constraintsStrictLabel: 'Mode strict',
    constraintsStrictOn: 'Activé (défaut)',
    constraintsStrictOff: 'Désactivé',
    constraintsBaseUrlLabel: 'Variable d’URL de base',
    constraintsSchemaCheckLabel: 'Module schema_check.py',
    constraintsSchemaCheckOn: 'Autorisé (jsonschema)',
    constraintsSchemaCheckOff: 'Non utilisé',
    constraintsModelLabel: 'Modèle Gemini',
    constraintsModelPlaceholder: 'Par défaut serveur',
    constraintsCustomRulesLabel: 'Règles métier complémentaires',
    constraintsCustomRulesPlaceholder:
      'Ex. : Utiliser Create Session avec verify=False ou exiger un tag Smoke.',
    constraintsReset: 'Réinitialiser',
    resultsTitle: 'Résultats de génération',
    tabRobot: 'Code Robot Framework',
    tabJson: 'JSON structuré',
    tabDiagnostics: 'Hypothèses et diagnostics',
    tabTechnical: 'Informations techniques',
    copyLabel: 'Copier',
    copiedLabel: 'Copié',
    downloadRobot: 'Télécharger .robot',
    downloadJson: 'Télécharger .json',
    stateIdleTitle: 'Aucune génération exécutée',
    stateIdleDesc:
      'Vérifiez le scénario Gherkin, la spécification OpenAPI et les contraintes KEREVAL puis cliquez sur « Générer les tests » pour interroger Gemini.',
    stateLoadingTitle: 'Traduction via Gemini et contrôles KEREVAL en cours...',
    stateTranslated: 'Génération réussie',
    stateNotTranslated: 'Génération refusée (not_translated)',
    stateErrorTitle: 'Erreur technique',
    compliancePartialBanner:
      'Des avertissements ou échecs de conformité déterministe ont été détectés sur le code généré.',
    importedLibrariesLabel: 'Bibliothèques importées',
    usedKeywordsLabel: 'Mots-clés utilisés',
    noLibrariesLabel: 'Aucun import Library explicite',
    noKeywordsLabel: 'Aucun mot-clé détecté',
    noRobotCodeTitle: 'Aucun code Robot Framework généré',
    noRobotCodeDesc:
      'Le Traducteur a retourné le statut not_translated. Consultez l’onglet Hypothèses et diagnostics pour connaître le motif.',
    assumptionsTitle: 'Hypothèses émises par le modèle',
    noAssumptions: 'Aucune hypothèse enregistrée.',
    unsupportedReasonTitle: 'Motif de non-traduction (unsupported_reason)',
    identifiedOperationTitle: 'Opération OpenAPI identifiée',
    noOperationIdentified: 'Aucune opération OpenAPI valide identifiée.',
    complianceTitle: 'Contrôle déterministe de conformité KEREVAL (7 vérifications)',
    complianceDisclaimer:
      'Ce contrôle statique d’interface est indépendant de Gemini et ne remplace pas le Validateur officiel du projet KEREVAL.',
    summaryExecuted: 'Exécutés',
    summaryNotExecuted: 'Non exécutés',
    summaryPartial: 'Couverture partielle',
    summaryFailed: 'Échecs',
    execStatusExecuted: 'Exécuté',
    execStatusNotExecuted: 'Non exécuté',
    coverageFull: 'Contrôle complet',
    coveragePartial: 'Détection partielle',
    outcomePassed: 'Conforme',
    outcomeFailed: 'Échec',
    outcomeIndeterminate: 'Indéterminé',
    outcomeNotRun: 'Non évalué',
    severityError: 'Erreur',
    severityWarning: 'Avertissement',
    severityInfo: 'Information',
    techModelLabel: 'Modèle Gemini utilisé',
    techStatusLabel: 'Statut de génération',
    techLibsLabel: 'Bibliothèques Robot Framework détectées',
    techConstraintsLabel: 'Contraintes appliquées',
    techCommErrorLabel: 'Erreur de communication Gemini',
    noCommError: 'Aucune erreur de communication signalée.',
    dismissLabel: 'Fermer',
    validationAcceptedLabel: 'Validation acceptée (aucune anomalie bloquante)',
    validationRejectedLabel: 'Validation refusée — anomalie(s) grave(s) bloquante(s)',
    validationNotEvaluatedLabel: 'Validation non acceptée — contrôles non exécutés',
    anomaliesSectionTitle: 'Anomalies détectées',
    anomaliesFilterAll: 'Toutes',
    anomaliesFilterCritical: 'Graves',
    anomaliesFilterMajor: 'Majeures',
    anomaliesFilterMinor: 'Mineures',
    anomaliesFilterInfoWarning: 'Autres',
    anomaliesEmptyAll: 'Aucune anomalie détectée sur cette génération.',
    anomaliesEmptyCategory: 'Aucune anomalie dans cette catégorie.',
    anomaliesEmptyFiltered: 'Aucune anomalie ne correspond au filtre sélectionné.',
    anomalyCatCriticalTitle: 'Graves (Critical)',
    anomalyCatCriticalDesc: 'Anomalies bloquantes compromettant la sécurité, l’intégrité ou la conformité stricte.',
    anomalyCatMajorTitle: 'Majeures (Major)',
    anomalyCatMajorDesc: 'Anomalies importantes entraînant un dysfonctionnement ou une non-conformité significative.',
    anomalyCatMinorTitle: 'Mineures (Minor)',
    anomalyCatMinorDesc: 'Anomalies de faible impact n’empêchant pas nécessairement l’exécution des tests.',
    anomalyCatInfoTitle: 'Autres (Info / Warning)',
    anomalyCatInfoDesc: 'Contrôles non exécutés, avertissements et points nécessitant une attention particulière.',
    anomalyNatureBlocking: 'Erreur bloquante',
    anomalyNatureWarning: 'Avertissement',
    anomalyNatureInfo: 'Information',
    anomalyDetailTitle: 'Détail de l’anomalie',
    anomalyDetailId: 'Identifiant',
    anomalyDetailSeverity: 'Gravité',
    anomalyDetailNature: 'Nature',
    anomalyDetailOrigin: 'Origine',
    anomalyDetailRule: 'Règle / Contrôle associé',
    anomalyDetailFileLine: 'Fichier et ligne',
    anomalyDetailSnippet: 'Extrait concerné',
    anomalyDetailRecommendation: 'Recommandation de correction',
    anomalyDetailCheckState: 'Exécution du contrôle',
    anomalyCloseDetail: 'Fermer le détail',
    anomalyLineLabel: 'Ligne',
    anomalyNoLineLabel: 'Ligne non précisée',
    anomalyViewDetailsHint: 'Sélectionner pour afficher le détail',
    checkNames: {
      unauthorized_libraries: {
        title: '1. Bibliothèques Robot Framework autorisées',
        limitation: null,
      },
      base_url_presence: {
        title: '2. Présence de ${baseUrl} dans les appels HTTP',
        limitation:
          'Détection statique partielle : une variable intermédiaire encapsulant ${baseUrl} peut ne pas être résolue.',
      },
      hardcoded_urls: {
        title: '3. Détection d’URLs codées en dur',
        limitation:
          'Détection statique partielle : des URLs assemblées dynamiquement par concaténation peuvent échapper au motif.',
      },
      http_status_assertion: {
        title: '4. Présence d’assertion sur le statut HTTP',
        limitation:
          'Détection syntaxique partielle : vérifie la présence d’un mot-clé d’assertion sans exécuter le test.',
      },
      scenario_id_preserved: {
        title: '5. Conservation de l’identifiant du scénario',
        limitation: null,
      },
      openapi_method_path_match: {
        title: '6. Cohérence méthode & chemin HTTP vs OpenAPI',
        limitation:
          'Détection partielle : la correspondance repose sur le chemin extrait statiquement et peut être indéterminée si le chemin utilise des variables.',
      },
      plaintext_secrets: {
        title: '7. Absence de secrets en clair (heuristique)',
        limitation:
          'Détection textuelle partielle uniquement : ce contrôle lexical ne constitue jamais une garantie complète de sécurité.',
      },
    },
  },
  en: {
    appName: 'Spec2Robot Studio',
    sidebarDescription:
      'Prototyping workbench for the KEREVAL Translator sub-agent (Gherkin + OpenAPI to Robot Framework).',
    sidebarConstraintsLink: 'KEREVAL Constraints',
    sidebarDemoReset: 'Reload demo scenario',
    whitelistTitle: 'KEREVAL Whitelist',
    mainTitle: 'Gherkin to Robot Framework',
    generateButton: 'Generate tests',
    generatingButton: 'Generating...',
    gherkinLabel: 'Gherkin Scenario',
    openapiLabel: 'OpenAPI Specification (YAML / JSON)',
    linesUnit: 'lines',
    clearLabel: 'Clear',
    validSpec: 'Valid OpenAPI 3.x',
    invalidSpec: 'Format error',
    constraintsTitle: 'KEREVAL Constraints',
    constraintsStrictLabel: 'Strict mode',
    constraintsStrictOn: 'Enabled (default)',
    constraintsStrictOff: 'Disabled',
    constraintsBaseUrlLabel: 'Base URL variable',
    constraintsSchemaCheckLabel: 'schema_check.py module',
    constraintsSchemaCheckOn: 'Allowed (jsonschema)',
    constraintsSchemaCheckOff: 'Not used',
    constraintsModelLabel: 'Gemini model',
    constraintsModelPlaceholder: 'Server default',
    constraintsCustomRulesLabel: 'Additional business rules',
    constraintsCustomRulesPlaceholder:
      'E.g.: Use Create Session with verify=False or require a Smoke tag.',
    constraintsReset: 'Reset',
    resultsTitle: 'Generation Results',
    tabRobot: 'Robot Framework Code',
    tabJson: 'Structured JSON',
    tabDiagnostics: 'Assumptions & Diagnostics',
    tabTechnical: 'Technical Info',
    copyLabel: 'Copy',
    copiedLabel: 'Copied',
    downloadRobot: 'Download .robot',
    downloadJson: 'Download .json',
    stateIdleTitle: 'No generation run yet',
    stateIdleDesc:
      'Review the Gherkin scenario, OpenAPI specification, and KEREVAL constraints, then select "Generate tests" to query Gemini.',
    stateLoadingTitle: 'Running Gemini translation and KEREVAL checks...',
    stateTranslated: 'Translation succeeded',
    stateNotTranslated: 'Translation refused (not_translated)',
    stateErrorTitle: 'Technical error',
    compliancePartialBanner:
      'Deterministic compliance checks flagged warnings or failures on the generated code.',
    importedLibrariesLabel: 'Imported libraries',
    usedKeywordsLabel: 'Keywords used',
    noLibrariesLabel: 'No explicit Library import',
    noKeywordsLabel: 'No keywords detected',
    noRobotCodeTitle: 'No Robot Framework code generated',
    noRobotCodeDesc:
      'The Translator returned not_translated. Open Assumptions & Diagnostics to inspect the reason.',
    assumptionsTitle: 'Model assumptions',
    noAssumptions: 'No assumptions recorded.',
    unsupportedReasonTitle: 'Refusal reason (unsupported_reason)',
    identifiedOperationTitle: 'Identified OpenAPI operation',
    noOperationIdentified: 'No valid OpenAPI operation identified.',
    complianceTitle: 'Deterministic KEREVAL compliance check (7 checks)',
    complianceDisclaimer:
      'This static UI check is independent of Gemini and does not replace the official KEREVAL Validator.',
    summaryExecuted: 'Executed',
    summaryNotExecuted: 'Not executed',
    summaryPartial: 'Partial coverage',
    summaryFailed: 'Failed',
    execStatusExecuted: 'Executed',
    execStatusNotExecuted: 'Not executed',
    coverageFull: 'Full check',
    coveragePartial: 'Partial detection',
    outcomePassed: 'Passed',
    outcomeFailed: 'Failed',
    outcomeIndeterminate: 'Indeterminate',
    outcomeNotRun: 'Not run',
    severityError: 'Error',
    severityWarning: 'Warning',
    severityInfo: 'Info',
    techModelLabel: 'Gemini model used',
    techStatusLabel: 'Generation status',
    techLibsLabel: 'Detected Robot Framework libraries',
    techConstraintsLabel: 'Applied constraints',
    techCommErrorLabel: 'Gemini communication error',
    noCommError: 'No communication errors reported.',
    dismissLabel: 'Dismiss',
    validationAcceptedLabel: 'Validation accepted (no blocking anomalies)',
    validationRejectedLabel: 'Validation rejected — blocking critical anomaly(ies)',
    validationNotEvaluatedLabel: 'Validation not accepted — checks not executed',
    anomaliesSectionTitle: 'Detected Anomalies',
    anomaliesFilterAll: 'All',
    anomaliesFilterCritical: 'Critical',
    anomaliesFilterMajor: 'Major',
    anomaliesFilterMinor: 'Minor',
    anomaliesFilterInfoWarning: 'Other',
    anomaliesEmptyAll: 'No anomalies detected for this generation.',
    anomaliesEmptyCategory: 'No anomalies in this category.',
    anomaliesEmptyFiltered: 'No anomalies match the selected severity filter.',
    anomalyCatCriticalTitle: 'Critical',
    anomalyCatCriticalDesc: 'Blocking anomalies compromising security, integrity, or strict compliance.',
    anomalyCatMajorTitle: 'Major',
    anomalyCatMajorDesc: 'Significant anomalies causing malfunction or major non-compliance.',
    anomalyCatMinorTitle: 'Minor',
    anomalyCatMinorDesc: 'Low-impact anomalies that do not necessarily prevent test execution.',
    anomalyCatInfoTitle: 'Other (Info / Warning)',
    anomalyCatInfoDesc: 'Unexecuted checks, warnings, and points requiring human attention.',
    anomalyNatureBlocking: 'Blocking error',
    anomalyNatureWarning: 'Warning',
    anomalyNatureInfo: 'Info',
    anomalyDetailTitle: 'Anomaly Detail',
    anomalyDetailId: 'Identifier',
    anomalyDetailSeverity: 'Severity',
    anomalyDetailNature: 'Nature',
    anomalyDetailOrigin: 'Origin',
    anomalyDetailRule: 'Rule / Check',
    anomalyDetailFileLine: 'File & line',
    anomalyDetailSnippet: 'Code snippet',
    anomalyDetailRecommendation: 'Fix recommendation',
    anomalyDetailCheckState: 'Check execution',
    anomalyCloseDetail: 'Close detail',
    anomalyLineLabel: 'Line',
    anomalyNoLineLabel: 'Line not specified',
    anomalyViewDetailsHint: 'Select to inspect details',
    checkNames: {
      unauthorized_libraries: {
        title: '1. Allowed Robot Framework libraries',
        limitation: null,
      },
      base_url_presence: {
        title: '2. ${baseUrl} presence in HTTP calls',
        limitation:
          'Partial static detection: an intermediate variable wrapping ${baseUrl} may not be resolved.',
      },
      hardcoded_urls: {
        title: '3. Hardcoded URL detection',
        limitation:
          'Partial static detection: dynamically concatenated URLs may evade static pattern matching.',
      },
      http_status_assertion: {
        title: '4. HTTP status assertion presence',
        limitation:
          'Partial syntax detection: verifies assertion keyword presence without executing the test.',
      },
      scenario_id_preserved: {
        title: '5. Scenario ID preservation',
        limitation: null,
      },
      openapi_method_path_match: {
        title: '6. HTTP method & path consistency vs OpenAPI',
        limitation:
          'Partial detection: relies on statically extracted path and may be indeterminate when variables are used.',
      },
      plaintext_secrets: {
        title: '7. Plaintext secrets absence (heuristic)',
        limitation:
          'Partial textual detection only: lexical pattern checks never provide a complete security guarantee.',
      },
    },
  },
};
