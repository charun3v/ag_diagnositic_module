from django.urls import path
from terminology import views

urlpatterns = [
    # Search & Lookup APIs (server-side autocomplete & tree browsing)
    path('api/icd11/search/', views.api_icd11_search, name='api_icd11_search'),
    path('api/icd11/tree/', views.api_icd11_tree, name='api_icd11_tree'),
    path('api/histology/search/', views.api_histology_search, name='api_histology_search'),
    path('api/sites/subsites/', views.api_anatomical_subsites, name='api_anatomical_subsites'),
    path('api/topography/search/', views.api_topography_search, name='api_topography_search'),
    path('api/topography/tree/', views.api_topography_tree, name='api_topography_tree'),
    path('api/topography/mapping-lookup/', views.api_topography_mapping_lookup, name='api_topography_mapping_lookup'),
    path('api/pathchart/validate/', views.api_pathchart_validate, name='api_pathchart_validate'),
    path('api/pathchart/histologies/', views.api_pathchart_histologies, name='api_pathchart_histologies'),
    path('api/pathchart/sites/', views.api_pathchart_sites, name='api_pathchart_sites'),
    path('api/pathchart/releases/', views.api_pathchart_releases, name='api_pathchart_releases'),
    path('api/pathchart/combination-detail/', views.api_pathchart_combination_detail, name='api_pathchart_combination_detail'),
    path('api/pathchart/compare/', views.api_pathchart_compare, name='api_pathchart_compare'),

    # Hierarchical Terminology Browsers
    path('icd11/browser/', views.icd11_browser_view, name='icd11_browser'),
    path('icdo-topography/browser/', views.topography_browser_view, name='topography_browser'),

    # Administrative Terminology Management
    path('admin-console/', views.terminology_admin_dashboard, name='terminology_admin_dashboard'),
    path('admin-console/import/', views.terminology_import_upload, name='terminology_import_upload'),
    path('admin-console/imports/', views.terminology_import_history_view, name='terminology_import_history'),
    path('admin-console/imports/<int:import_id>/', views.terminology_import_detail_view, name='terminology_import_detail'),
    path('admin-console/releases/', views.releases_manage_view, name='terminology_releases_manage'),
    path('admin-console/topography-mappings/', views.topography_mappings_manage_view, name='terminology_topography_mappings'),
    path('admin-console/pathchart/', views.pathchart_explorer_view, name='terminology_pathchart_explorer'),
    path('admin-console/missing-histologies/', views.missing_histologies_review_view, name='terminology_missing_histologies'),
    path('admin-console/search/', views.terminology_search_view, name='terminology_search'),
    path('admin-console/synonyms/', views.synonyms_manage_view, name='terminology_synonyms_manage'),
    path('admin-console/sites/', views.sites_manage_view, name='terminology_sites_manage'),
    path('admin-console/lookups/', views.lookups_manage_view, name='terminology_lookups_manage'),
]
