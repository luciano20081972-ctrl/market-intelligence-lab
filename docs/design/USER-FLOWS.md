# User flows and route inventory

## Research workspace

1. Open Dashboard to check service readiness, market coverage, alert counts and source refresh status.
2. Open Watchlists to work with tracked securities, or open Market Research to search the catalog. Save the query URL if needed.
3. Open a security for the stored price, chart, source and observation table. Use Back to resume the filtered catalog.
4. Open More & administration and search for Research Funnel. Run the deterministic screen, read the dated stage counts, and open screening evidence or a candidate. Direct candidate links, reload and browser history use the existing route and auth guard.
5. Use Strategy Lab and Backtest Results to review historical experiments. Use the simulated portfolio area to inspect paper-only results separately from validated findings.
6. Use Data & provenance and the advanced operations links to investigate data quality, refresh schedules, source manifests, audit history, and workspace settings.

## Navigation structure

Markets, strategy testing, simulated portfolios, and data are primary groups. Advanced research, world data, service operations and settings remain discoverable through the named disclosure. Search inside the disclosure filters by destination label. Escape closes it when focus is inside, and selecting a detail route keeps its parent visible. The primary group strip scrolls locally at narrow widths. The header reports the active section and destination even when its link has scrolled within the rail.

The following inventory is sourced from `apps/web/src/App.tsx`. Parameter paths remain supported. Sign-in and reset-password are public entry points. The remaining inventory is inside the existing protected workspace.

### Access and workspace

| Route | View |
| --- | --- |
| `/sign-in` | SignIn |
| `/reset-password` | PasswordReset |
| `/profile` | UserProfile |
| `/workspace` | WorkspaceSettings |
| `/audit` | AuditLog |
| `/status` | SystemStatus |
| `/docs` | Documentation |

### Dashboard and markets

| Route | View |
| --- | --- |
| `/` | Overview |
| `/watchlists` | Watchlists |
| `/assets` | AssetExplorer |
| `/assets/:symbol` | AssetDetail |
| `/sec` | SecFilings |
| `/sec/filings/:id` | SecFilingDetail |
| `/sec/insiders` | SecInsiderTransactions |
| `/sec/holdings` | SecInstitutionalHoldings |
| `/corporate-actions` | CorporateActions |
| `/exchange-calendar` | ExchangeCalendar |

### Research and experiments

| Route | View |
| --- | --- |
| `/economic-graph` | EconomicGraphExplorer |
| `/driver-profiles` | CompanyDriverProfile |
| `/relationship-evidence` | RelationshipEvidence |
| `/data-relevance` | DataRelevance |
| `/entity-resolution` | EntityResolutionReview |
| `/research/universe` | ResearchUniversePage |
| `/research/features` | FeatureCatalog |
| `/research/features/explorer` | FeatureExplorer |
| `/research/funnel` | ResearchFunnel |
| `/research/screening-runs/:id` | ScreeningRunDetail |
| `/research/candidates` | ResearchCandidateDetail |
| `/research/candidates/:id` | ResearchCandidateDetail |
| `/research/budgets` | ResearchBudgetDashboard |
| `/research/lineage/:id` | FeatureLineageViewer |
| `/research/hypotheses` | HypothesisLab |
| `/research/hypotheses/:id` | HypothesisDetail |
| `/research/experiments/:id` | FactorExperimentDetail |
| `/research/experiments/:id/walk-forward` | WalkForwardResults |
| `/research/experiments/:id/robustness` | RobustnessMatrix |
| `/research/experiments/:id/statistics` | FactorStatisticsPage |
| `/research/experiments/:id/gates` | ValidationGates |
| `/research/engines` | ResearchEngineStatusPage |
| `/research/memory` | ResearchMemoryPage |
| `/research/memory/:id` | ResearchMemoryDetail |
| `/research/contradictions` | ResearchContradictionsPage |
| `/research/regimes` | ResearchRegimeContextPage |
| `/research/signal-independence` | SignalIndependencePage |
| `/research/factor-redundancy` | FactorRedundancyPage |
| `/research/factor-clusters` | FactorClustersPage |
| `/research/divergence` | DivergenceMonitorPage |
| `/research/divergence/:id` | DivergenceDetailPage |
| `/research/information-value` | InformationValuePage |
| `/research/method-reliability` | ResearchMethodReliabilityPage |
| `/research/skeptic` | AdversarialReviewPage |
| `/research/skeptic/reviews/:id` | ChallengeDetailPage |
| `/research/skeptic/challenges` | SkepticChallengesPage |
| `/research/scenarios` | ScenarioLabPage |
| `/research/scenarios/compare` | ScenarioComparisonPage |
| `/research/scenarios/:id` | ScenarioDetailPage |
| `/research/counterfactuals` | CounterfactualLabPage |
| `/research/counterfactuals/:id` | CounterfactualDetailPage |
| `/research/confidence` | ResearchConfidencePage |
| `/research/dossiers` | ResearchDossierPage |
| `/research/dossiers/:id` | ResearchDossierDetailPage |
| `/research/forecasts` | ProspectiveForecastsPage |
| `/research/outcomes` | OutcomeMonitorPage |
| `/research/calibration` | CalibrationPage |
| `/research/calibration/confidence` | CalibrationPage |
| `/research/reliability` | ReliabilityPage |
| `/research/feedback` | FeedbackPage |

### Backtests and simulated portfolios

| Route | View |
| --- | --- |
| `/strategies` | StrategyLab |
| `/backtests` | Backtests |
| `/backtests/:id` | BacktestDetail |
| `/backtests/:id/manifest` | BacktestManifest |
| `/backtests/:id/validation` | BacktestValidation |
| `/paper-portfolios` | PaperPortfolios |
| `/paper-portfolios/:id` | PaperPortfolioDetail |
| `/paper-portfolios/:id/order` | SimulatedOrderTicket |
| `/paper-portfolios/:id/risk` | RiskSettings |
| `/paper/lab` | PaperPortfolioLabPage |
| `/paper/performance` | PaperPerformancePage |
| `/paper/attribution` | PortfolioAttributionPage |
| `/analytics` | AnalyticsComparison |
| `/optimization` | OptimizationExperiment |

### Data and provenance

| Route | View |
| --- | --- |
| `/data-sources` | DataSources |
| `/world-data` | WorldDataSources |
| `/world-data/sources/:id` | WorldDataSourceDetail |
| `/world-data/manifests` | DataManifests |
| `/world-data/manifests/:id` | DataManifestDetail |
| `/world-data/macro` | MacroExplorer |
| `/world-data/energy` | EnergyExplorer |
| `/providers` | Providers |
| `/providers/:id` | ProviderDetail |
| `/imports` | ImportJobs |
| `/imports/:id` | ImportJobDetail |
| `/reconciliation` | Reconciliation |
| `/provider-comparisons` | ProviderComparisons |
| `/data-quality` | DataQuality |

### Operations

| Route | View |
| --- | --- |
| `/operations` | Operations |
| `/schedules` | Schedules |
| `/infrastructure` | InfrastructureServices |
| `/upstream` | UpstreamIntegrations |
| `/upstream/licenses` | UpstreamLicenseInventory |
| `/upstream/engines` | OptionalEngineStatus |
