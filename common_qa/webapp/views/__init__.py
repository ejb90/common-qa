"""QA dashboard module for views."""

from __future__ import annotations

from common_qa.webapp.views.all_runs import show_all_runs
from common_qa.webapp.views.compare_collection import show_compare_collection
from common_qa.webapp.views.compare_run import show_compare_run
from common_qa.webapp.views.compare_versions import show_version_comparison
from common_qa.webapp.views.models import show_models_tab
from common_qa.webapp.views.outliers import show_outlier_runs
from common_qa.webapp.views.pie_charts import show_pie_charts
from common_qa.webapp.views.regression_policies import show_regression_policies
from common_qa.webapp.views.run_detail import show_run_detail
from common_qa.webapp.views.saved_comparisons import show_saved_comparisons
from common_qa.webapp.views.versions import show_versions_tab

__all__ = [
    "show_all_runs",
    "show_compare_collection",
    "show_compare_run",
    "show_models_tab",
    "show_outlier_runs",
    "show_pie_charts",
    "show_regression_policies",
    "show_run_detail",
    "show_saved_comparisons",
    "show_version_comparison",
    "show_versions_tab",
]
