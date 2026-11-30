(function () {
    'use strict';

    function debounce(fn, delay) {
        let timer = null;
        return function (...args) {
            clearTimeout(timer);
            timer = setTimeout(() => fn.apply(this, args), delay);
        };
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text || '';
        return div.innerHTML;
    }

    // Reusable server-side autocomplete widget with keyboard navigation & pagination
    function initAutocomplete(config) {
        const input = document.getElementById(config.inputId);
        const resultsEl = document.getElementById(config.resultsId);
        const hiddenIdEl = document.getElementById(config.hiddenId);
        const chipEl = document.getElementById(config.chipId);
        if (!input || !resultsEl || !hiddenIdEl) return null;

        let activeIndex = -1;
        let currentItems = [];
        let currentOffset = 0;
        let currentQuery = '';

        function renderResults(items, hasMore, append) {
            if (!append) {
                resultsEl.innerHTML = '';
                currentItems = [];
                activeIndex = -1;
            } else {
                const moreBtn = resultsEl.querySelector('.ac-load-more');
                if (moreBtn) moreBtn.remove();
            }

            if (!items.length && !append) {
                resultsEl.innerHTML = '<div class="autocomplete-item"><span class="ac-meta">No matching terminology found.</span></div>';
                resultsEl.classList.add('open');
                return;
            }

            const startIdx = currentItems.length;
            currentItems = currentItems.concat(items);

            items.forEach((item, idx) => {
                const div = document.createElement('div');
                div.className = 'autocomplete-item';
                div.setAttribute('role', 'option');
                div.dataset.index = String(startIdx + idx);
                div.innerHTML = config.renderItem(item);
                div.addEventListener('mousedown', (e) => {
                    e.preventDefault();
                    selectItem(item);
                });
                resultsEl.appendChild(div);
            });

            if (hasMore) {
                const more = document.createElement('div');
                more.className = 'autocomplete-item ac-load-more';
                more.innerHTML = '<span class="ac-meta" style="color:#005a9e;font-weight:700;">Load more results...</span>';
                more.addEventListener('mousedown', (e) => {
                    e.preventDefault();
                    fetchPage(currentQuery, currentOffset + 25, true);
                });
                resultsEl.appendChild(more);
            }

            resultsEl.classList.add('open');
        }

        function fetchPage(q, offset, append) {
            currentQuery = q;
            currentOffset = offset;
            const url = `${config.endpoint}?q=${encodeURIComponent(q)}&limit=25&offset=${offset}`;
            fetch(url, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((data) => {
                    renderResults(data.results || [], Boolean(data.has_more), append);
                })
                .catch(() => {
                    resultsEl.innerHTML = '<div class="autocomplete-item"><span class="ac-meta">Search error.</span></div>';
                    resultsEl.classList.add('open');
                });
        }

        function selectItem(item) {
            hiddenIdEl.value = item.id;
            resultsEl.classList.remove('open');
            input.value = '';
            if (chipEl) {
                chipEl.innerHTML = config.renderChip(item);
                chipEl.style.display = 'flex';
                const clearBtn = chipEl.querySelector('[data-clear-ac]');
                if (clearBtn) {
                    clearBtn.addEventListener('click', () => clearSelection());
                }
            }
            if (config.onSelect) config.onSelect(item);
        }

        function clearSelection() {
            hiddenIdEl.value = '';
            if (chipEl) {
                chipEl.innerHTML = '';
                chipEl.style.display = 'none';
            }
            if (config.onClear) config.onClear();
        }

        const debouncedFetch = debounce(() => fetchPage(input.value.trim(), 0, false), 220);
        input.addEventListener('input', debouncedFetch);
        input.addEventListener('focus', () => {
            if (!resultsEl.classList.contains('open')) {
                fetchPage(input.value.trim(), 0, false);
            }
        });

        input.addEventListener('keydown', (e) => {
            const optionEls = resultsEl.querySelectorAll('.autocomplete-item[data-index]');
            if (!resultsEl.classList.contains('open') || !optionEls.length) return;

            if (e.key === 'ArrowDown') {
                e.preventDefault();
                activeIndex = Math.min(activeIndex + 1, optionEls.length - 1);
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                activeIndex = Math.max(activeIndex - 1, 0);
            } else if (e.key === 'Enter' && activeIndex >= 0) {
                e.preventDefault();
                const chosen = currentItems[activeIndex];
                if (chosen) selectItem(chosen);
                return;
            } else if (e.key === 'Escape') {
                resultsEl.classList.remove('open');
                return;
            } else {
                return;
            }

            optionEls.forEach((el, i) => {
                el.classList.toggle('active', i === activeIndex);
                if (i === activeIndex) el.scrollIntoView({ block: 'nearest' });
            });
        });

        document.addEventListener('click', (e) => {
            if (!input.contains(e.target) && !resultsEl.contains(e.target)) {
                resultsEl.classList.remove('open');
            }
        });

        if (chipEl) {
            const existingClear = chipEl.querySelector('[data-clear-ac]');
            if (existingClear) existingClear.addEventListener('click', clearSelection);
        }

        return { selectItem, clearSelection };
    }

    document.addEventListener('DOMContentLoaded', () => {
        const formEl = document.getElementById('dx-entry-form');
        if (!formEl) return;

        const categoryEl = document.getElementById('id_diagnosis_category');
        const workflowEl = document.getElementById('id_entry_workflow');
        const siteEl = document.getElementById('id_primary_site');
        const subsiteEl = document.getElementById('id_anatomical_subsite');
        const lateralityEl = document.getElementById('id_laterality');
        const lateralityField = document.getElementById('field-laterality');
        const availEl = document.getElementById('id_histopathology_availability');
        const integratedEl = document.getElementById('id_integrated_diagnosis');
        const previewEl = document.getElementById('id_generated_preview');

        const morphReadonly = document.getElementById('ro-morphology-code');
        const behReadonly = document.getElementById('ro-behaviour-code');
        const behDescReadonly = document.getElementById('ro-behaviour-desc');
        const secIcdCode = document.getElementById('sec-icd11-code');
        const secIcdVer = document.getElementById('sec-icd11-version');
        const secHistCode = document.getElementById('sec-histology-code');
        const secTopoCode = document.getElementById('sec-topo-code');
        const roTopoCode = document.getElementById('ro-topography-code');
        const roTopoVer = document.getElementById('ro-topography-version');
        const topoHiddenEl = document.getElementById('id_icdo_topography_id');
        const topoStatusHint = document.getElementById('topo-mapping-status');
        const topoCandidatesBox = document.getElementById('topo-mapping-candidates');
        const overrideBox = document.getElementById('field-topo-override');
        let topoManualOverride = Boolean(topoHiddenEl && topoHiddenEl.value);
        let currentApprovedIds = [];

        let previewTouched = false;
        if (previewEl && previewEl.value.trim()) {
            previewTouched = true;
            previewEl.addEventListener('input', () => { previewTouched = true; });
        } else if (previewEl) {
            previewEl.addEventListener('input', () => { previewTouched = true; });
        }

        const refreshPreview = debounce(() => {
            if (!previewEl || previewTouched) return;
            const params = new URLSearchParams({
                category: categoryEl ? categoryEl.value : 'solid_tumour',
                icd11_entity_id: document.getElementById('id_icd11_entity_id')?.value || '',
                primary_site_id: siteEl?.value || '',
                anatomical_subsite_id: subsiteEl?.value || '',
                icdo_topography_id: topoHiddenEl?.value || '',
                laterality: lateralityEl?.value || '',
                histology_term_id: document.getElementById('id_histology_term_id')?.value || '',
                integrated_diagnosis: integratedEl?.value || '',
            });
            fetch(`/diagnosis/api/preview/?${params.toString()}`, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((d) => {
                    if (!previewTouched && d.preview !== undefined) {
                        previewEl.value = d.preview;
                    }
                })
                .catch(() => {});
        }, 180);

        // 1. ICD-11 Autocomplete
        const icdAc = initAutocomplete({
            inputId: 'icd11-search-input',
            resultsId: 'icd11-search-results',
            hiddenId: 'id_icd11_entity_id',
            chipId: 'icd11-selected-chip',
            endpoint: '/terminology/api/icd11/search/',
            renderItem: (item) => {
                const syn = item.matched_synonym ? ` <span class="dx-badge">Alias: ${escapeHtml(item.matched_synonym)}</span>` : '';
                const grp = item.group_label ? `${escapeHtml(item.group_label)} &bull; ` : '';
                return `<div class="ac-title">${escapeHtml(item.clean_title)} ${syn}</div>
                        <div class="ac-meta"><strong>${escapeHtml(item.code)}</strong> &bull; ${grp}Ch. ${escapeHtml(item.chapter_no)}</div>`;
            },
            renderChip: (item) => {
                return `<div><strong>${escapeHtml(item.code)}</strong> — ${escapeHtml(item.clean_title)}</div>
                        <button type="button" class="btn-access btn-sm" data-clear-ac>Clear</button>`;
            },
            onSelect: (item) => {
                if (secIcdCode) secIcdCode.textContent = item.code || '—';
                if (secIcdVer) secIcdVer.textContent = item.source_version || '—';
                refreshPreview();
            },
            onClear: () => {
                if (secIcdCode) secIcdCode.textContent = '—';
                if (secIcdVer) secIcdVer.textContent = '—';
                refreshPreview();
            },
        });

        // 2. Histopathology Autocomplete
        initAutocomplete({
            inputId: 'histology-search-input',
            resultsId: 'histology-search-results',
            hiddenId: 'id_histology_term_id',
            chipId: 'histology-selected-chip',
            endpoint: '/terminology/api/histology/search/',
            renderItem: (item) => {
                const pref = item.is_preferred ? '<span class="dx-badge status-active">Preferred</span>' : '<span class="dx-badge">Synonym</span>';
                const al = item.matched_alias ? ` <span class="dx-badge">Alias: ${escapeHtml(item.matched_alias)}</span>` : '';
                return `<div class="ac-title">${escapeHtml(item.histology_term)} — <strong>${escapeHtml(item.combined_code)}</strong> ${pref}${al}</div>
                        <div class="ac-meta">Behaviour /${escapeHtml(item.behaviour_code)}: ${escapeHtml(item.behaviour_description)}</div>`;
            },
            renderChip: (item) => {
                return `<div><strong>${escapeHtml(item.histology_term)}</strong> — ${escapeHtml(item.combined_code)} (${escapeHtml(item.behaviour_description)})</div>
                        <button type="button" class="btn-access btn-sm" data-clear-ac>Clear</button>`;
            },
            onSelect: (item) => {
                if (morphReadonly) morphReadonly.value = item.morphology_code || '';
                if (behReadonly) behReadonly.value = item.behaviour_code || '';
                if (behDescReadonly) behDescReadonly.value = item.behaviour_description || '';
                if (secHistCode) secHistCode.textContent = item.combined_code || '—';
                refreshPreview();
            },
            onClear: () => {
                if (morphReadonly) morphReadonly.value = '';
                if (behReadonly) behReadonly.value = '';
                if (behDescReadonly) behDescReadonly.value = '';
                if (secHistCode) secHistCode.textContent = '—';
                refreshPreview();
            },
        });

        // 2b. Official ICD-O Topography Autocomplete
        const topoAc = initAutocomplete({
            inputId: 'topography-search-input',
            resultsId: 'topography-search-results',
            hiddenId: 'id_icdo_topography_id',
            chipId: 'topography-selected-chip',
            endpoint: '/terminology/api/topography/search/',
            renderItem: (item) => {
                const matchTag = item.matched_term ? ` <span class="dx-badge">Term: ${escapeHtml(item.matched_term)}</span>` : '';
                const pLabel = item.parent_code ? `${escapeHtml(item.parent_code)} ${escapeHtml(item.parent_term)}` : '';
                return `<div class="ac-title"><strong>${escapeHtml(item.code)}</strong> — ${escapeHtml(item.clean_display_term)} ${matchTag}</div>
                        <div class="ac-meta">${pLabel} &bull; ${escapeHtml(item.release_version)}</div>`;
            },
            renderChip: (item) => {
                return `<div><strong>${escapeHtml(item.code)}</strong> — ${escapeHtml(item.clean_display_term)}</div>
                        <button type="button" class="btn-access btn-sm" data-clear-ac>Clear</button>`;
            },
            onSelect: (item) => {
                topoManualOverride = true;
                if (roTopoCode) roTopoCode.value = item.code || '';
                if (roTopoVer) roTopoVer.value = item.release_version || '';
                if (secTopoCode) secTopoCode.textContent = item.code || '—';
                if (overrideBox) {
                    const needsOverride = currentApprovedIds.length > 0 && !currentApprovedIds.includes(Number(item.id));
                    overrideBox.style.display = needsOverride ? '' : 'none';
                }
                refreshPreview();
            },
            onClear: () => {
                topoManualOverride = false;
                if (roTopoCode) roTopoCode.value = '';
                if (roTopoVer) roTopoVer.value = '';
                if (secTopoCode) secTopoCode.textContent = '—';
                if (overrideBox) overrideBox.style.display = 'none';
                refreshPreview();
            },
        });

        function checkApprovedTopographyMapping(clearStale) {
            if (!siteEl || !topoAc) return;
            const sId = siteEl.value || '';
            const subId = subsiteEl ? subsiteEl.value : '';
            if (!sId && !subId) {
                currentApprovedIds = [];
                if (topoCandidatesBox) topoCandidatesBox.innerHTML = '';
                if (topoStatusHint) topoStatusHint.textContent = '';
                if (clearStale) topoAc.clearSelection();
                return;
            }
            fetch(`/terminology/api/topography/mapping-lookup/?site_id=${encodeURIComponent(sId)}&subsite_id=${encodeURIComponent(subId)}`, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((data) => {
                    const cands = data.approved_candidates || [];
                    currentApprovedIds = cands.map((c) => Number(c.id));
                    if (topoCandidatesBox) topoCandidatesBox.innerHTML = '';

                    if (clearStale && topoHiddenEl && topoHiddenEl.value) {
                        const currId = Number(topoHiddenEl.value);
                        if (!currentApprovedIds.includes(currId)) {
                            topoAc.clearSelection();
                        }
                    }

                    if (data.approved_topography) {
                        if (!topoManualOverride || !topoHiddenEl.value) {
                            topoAc.selectItem(data.approved_topography);
                            topoManualOverride = false;
                        }
                        if (topoStatusHint) topoStatusHint.textContent = 'Approved local-to-ICD-O mapping applied.';
                    } else if (cands.length > 1) {
                        if (topoStatusHint) topoStatusHint.textContent = 'Multiple approved ICD-O candidates exist — select one explicitly:';
                        if (topoCandidatesBox) {
                            cands.forEach((cand) => {
                                const btn = document.createElement('button');
                                btn.type = 'button';
                                btn.className = 'btn-access btn-sm';
                                btn.textContent = `${cand.code} — ${cand.clean_display_term}`;
                                btn.addEventListener('click', () => topoAc.selectItem(cand));
                                topoCandidatesBox.appendChild(btn);
                            });
                        }
                    } else if (data.has_unapproved_mapping) {
                        if (topoStatusHint) topoStatusHint.textContent = 'Local mapping is pending review (not auto-applied). Search official ICD-O code directly if known.';
                    } else {
                        if (topoStatusHint) topoStatusHint.textContent = 'No approved local mapping; search official ICD-O code directly if needed.';
                    }
                    if (overrideBox && topoHiddenEl) {
                        const needsOverride = currentApprovedIds.length > 0 && topoHiddenEl.value && !currentApprovedIds.includes(Number(topoHiddenEl.value));
                        overrideBox.style.display = needsOverride ? '' : 'none';
                    }
                })
                .catch(() => {});
        }

        // 3. Dependent local anatomical subsites + laterality applicability
        function loadSubsites(siteId, preserveVal) {
            if (!subsiteEl) return;
            if (!siteId) {
                subsiteEl.innerHTML = '<option value="">-- Select anatomical subsite --</option>';
                if (lateralityField) lateralityField.style.opacity = '1';
                refreshPreview();
                return;
            }
            fetch(`/terminology/api/sites/subsites/?site_id=${encodeURIComponent(siteId)}`, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((data) => {
                    const prev = preserveVal || subsiteEl.value;
                    subsiteEl.innerHTML = '<option value="">-- Select anatomical subsite --</option>';
                    (data.subsites || []).forEach((s) => {
                        const opt = document.createElement('option');
                        opt.value = String(s.id);
                        opt.textContent = s.subsite_name;
                        if (String(s.id) === String(prev)) opt.selected = true;
                        subsiteEl.appendChild(opt);
                    });
                    if (lateralityField && lateralityEl) {
                        if (data.laterality_applicable === false) {
                            lateralityField.style.opacity = '0.75';
                            if (!lateralityEl.value || lateralityEl.value === 'unknown') {
                                lateralityEl.value = 'not_applicable';
                            }
                        } else {
                            lateralityField.style.opacity = '1';
                        }
                    }
                    refreshPreview();
                })
                .catch(() => {});
        }

        if (siteEl) {
            siteEl.addEventListener('change', () => {
                loadSubsites(siteEl.value, '');
                checkApprovedTopographyMapping(true);
            });
            if (siteEl.value) {
                loadSubsites(siteEl.value, subsiteEl ? subsiteEl.value : '');
                checkApprovedTopographyMapping(false);
            }
        }
        if (subsiteEl) {
            subsiteEl.addEventListener('change', () => {
                refreshPreview();
                checkApprovedTopographyMapping(true);
            });
        }
        if (lateralityEl) lateralityEl.addEventListener('change', refreshPreview);
        if (integratedEl) integratedEl.addEventListener('input', refreshPreview);

        // 4. Conditional visibility by Category + Histopathology Availability
        function updateConditionalSections() {
            const cat = categoryEl ? categoryEl.value : 'solid_tumour';
            const isOther = cat === 'other_medical';
            const isHaem = cat === 'haematolymphoid';
            const isCns = cat === 'cns_tumour';

            document.querySelectorAll('.oncology-only').forEach((el) => {
                el.style.display = isOther ? 'none' : '';
            });
            document.querySelectorAll('.haem-cns-only').forEach((el) => {
                el.style.display = (isHaem || isCns) ? '' : 'none';
            });
            document.querySelectorAll('.haem-only').forEach((el) => {
                el.style.display = isHaem ? '' : 'none';
            });

            const siteLabel = document.getElementById('label-primary-site');
            if (siteLabel) {
                siteLabel.textContent = isHaem ? 'Primary Anatomical Site (optional for haematolymphoid)' : 'Primary Anatomical Site (Local Phase 1)';
            }

            const availCode = availEl && availEl.options[availEl.selectedIndex]
                ? availEl.options[availEl.selectedIndex].text.toLowerCase()
                : '';
            const isAvail = availCode === 'available';
            const histAvailableBox = document.getElementById('histo-available-fields');
            const histPartialBox = document.getElementById('histo-partial-fields');
            if (histAvailableBox) histAvailableBox.style.display = isAvail ? '' : 'none';
            if (histPartialBox) histPartialBox.style.display = (!isAvail && !isOther) ? '' : 'none';
        }

        if (categoryEl) {
            categoryEl.addEventListener('change', () => {
                updateConditionalSections();
                refreshPreview();
            });
        }
        if (availEl) {
            availEl.addEventListener('change', updateConditionalSections);
        }

        // 5. Workflow switcher (reorders cards visually while preserving all entered values)
        function applyWorkflowOrder() {
            const wf = workflowEl ? workflowEl.value : 'diagnosis_first';
            const cardIcd = document.getElementById('card-icd11');
            const cardSite = document.getElementById('card-site');
            const cardHisto = document.getElementById('card-histo');
            if (!cardIcd || !cardSite || !cardHisto) return;

            if (wf === 'site_first') {
                cardSite.style.order = '1';
                cardHisto.style.order = '2';
                cardIcd.style.order = '3';
            } else if (wf === 'histology_first') {
                cardHisto.style.order = '1';
                cardSite.style.order = '2';
                cardIcd.style.order = '3';
            } else {
                cardIcd.style.order = '1';
                cardSite.style.order = '2';
                cardHisto.style.order = '3';
            }
        }

        document.querySelectorAll('[data-workflow-btn]').forEach((btn) => {
            btn.addEventListener('click', () => {
                if (workflowEl) workflowEl.value = btn.dataset.workflowBtn;
                document.querySelectorAll('[data-workflow-btn]').forEach((b) => b.classList.remove('btn-primary-action'));
                btn.classList.add('btn-primary-action');
                applyWorkflowOrder();
            });
        });

        updateConditionalSections();
        applyWorkflowOrder();

        // 6. Optional ICD-11 Hierarchical Browser Modal
        const modal = document.getElementById('icd11-tree-modal');
        const openTreeBtn = document.getElementById('open-icd11-tree-btn');
        const closeTreeBtn = document.getElementById('close-icd11-tree-btn');
        const treeContainer = document.getElementById('icd11-tree-container');

        function loadTreeNodes(parentId, targetContainer) {
            const url = parentId ? `/terminology/api/icd11/tree/?parent_id=${parentId}` : '/terminology/api/icd11/tree/';
            fetch(url, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((data) => {
                    targetContainer.innerHTML = '';
                    (data.nodes || []).forEach((node) => {
                        const row = document.createElement('div');
                        row.style.marginLeft = `${Math.min(node.hierarchy_depth, 8) * 14}px`;
                        row.className = 'tree-node-row';

                        if (node.has_children) {
                            const expBtn = document.createElement('button');
                            expBtn.type = 'button';
                            expBtn.className = 'btn-access btn-sm';
                            expBtn.textContent = '+';
                            const childBox = document.createElement('div');
                            childBox.style.display = 'none';
                            let loaded = false;
                            expBtn.addEventListener('click', () => {
                                const opening = childBox.style.display === 'none';
                                childBox.style.display = opening ? 'block' : 'none';
                                expBtn.textContent = opening ? '−' : '+';
                                if (opening && !loaded) {
                                    loaded = true;
                                    loadTreeNodes(node.id, childBox);
                                }
                            });
                            row.appendChild(expBtn);

                            const label = document.createElement('span');
                            label.style.flex = '1';
                            label.innerHTML = `${node.code ? '<strong>' + escapeHtml(node.code) + '</strong> — ' : ''}${escapeHtml(node.clean_title)} <span class="help-hint">(${escapeHtml(node.class_kind)})</span>`;
                            row.appendChild(label);

                            if (node.is_selectable) {
                                const selBtn = document.createElement('button');
                                selBtn.type = 'button';
                                selBtn.className = 'btn-access btn-primary-action btn-sm';
                                selBtn.textContent = 'Select';
                                selBtn.addEventListener('click', () => {
                                    if (icdAc) icdAc.selectItem(node);
                                    if (modal) modal.style.display = 'none';
                                });
                                row.appendChild(selBtn);
                            }

                            targetContainer.appendChild(row);
                            targetContainer.appendChild(childBox);
                        } else {
                            const label = document.createElement('span');
                            label.style.flex = '1';
                            label.innerHTML = `${node.code ? '<strong>' + escapeHtml(node.code) + '</strong> — ' : ''}${escapeHtml(node.clean_title)}`;
                            row.appendChild(label);

                            if (node.is_selectable) {
                                const selBtn = document.createElement('button');
                                selBtn.type = 'button';
                                selBtn.className = 'btn-access btn-primary-action btn-sm';
                                selBtn.textContent = 'Select';
                                selBtn.addEventListener('click', () => {
                                    if (icdAc) icdAc.selectItem(node);
                                    if (modal) modal.style.display = 'none';
                                });
                                row.appendChild(selBtn);
                            }
                            targetContainer.appendChild(row);
                        }
                    });
                });
        }

        if (openTreeBtn && modal && treeContainer) {
            let treeInitialized = false;
            openTreeBtn.addEventListener('click', () => {
                modal.style.display = 'block';
                if (!treeInitialized) {
                    treeInitialized = true;
                    loadTreeNodes(null, treeContainer);
                }
            });
            if (closeTreeBtn) {
                closeTreeBtn.addEventListener('click', () => { modal.style.display = 'none'; });
            }
        }

        // 7. Optional ICD-O Topography Hierarchical Browser Modal
        const topoModal = document.getElementById('topo-tree-modal');
        const openTopoBtn = document.getElementById('open-topo-tree-btn');
        const closeTopoBtn = document.getElementById('close-topo-tree-btn');
        const topoTreeContainer = document.getElementById('topo-tree-container');

        function loadTopoTree(parentId, targetContainer) {
            const url = parentId ? `/terminology/api/topography/tree/?parent_id=${parentId}` : '/terminology/api/topography/tree/';
            fetch(url, { credentials: 'same-origin' })
                .then((r) => r.json())
                .then((data) => {
                    targetContainer.innerHTML = '';
                    (data.nodes || []).forEach((node) => {
                        const row = document.createElement('div');
                        row.className = 'tree-node-row';
                        row.style.marginLeft = parentId ? '18px' : '0';

                        if (node.has_children) {
                            const expBtn = document.createElement('button');
                            expBtn.type = 'button';
                            expBtn.className = 'btn-access btn-sm';
                            expBtn.textContent = '+';
                            const childBox = document.createElement('div');
                            childBox.style.display = 'none';
                            let loaded = false;
                            expBtn.addEventListener('click', () => {
                                const opening = childBox.style.display === 'none';
                                childBox.style.display = opening ? 'block' : 'none';
                                expBtn.textContent = opening ? '−' : '+';
                                if (opening && !loaded) {
                                    loaded = true;
                                    loadTopoTree(node.id, childBox);
                                }
                            });
                            row.appendChild(expBtn);

                            const label = document.createElement('span');
                            label.style.flex = '1';
                            label.innerHTML = `<strong>${escapeHtml(node.code)}</strong> — ${escapeHtml(node.clean_display_term)} <span class="help-hint">(Category — non-selectable)</span>`;
                            row.appendChild(label);

                            targetContainer.appendChild(row);
                            targetContainer.appendChild(childBox);
                        } else {
                            const label = document.createElement('span');
                            label.style.flex = '1';
                            label.innerHTML = `<strong>${escapeHtml(node.code)}</strong> — ${escapeHtml(node.clean_display_term)}`;
                            row.appendChild(label);

                            if (node.is_selectable) {
                                const selBtn = document.createElement('button');
                                selBtn.type = 'button';
                                selBtn.className = 'btn-access btn-primary-action btn-sm';
                                selBtn.textContent = 'Select';
                                selBtn.addEventListener('click', () => {
                                    if (topoAc) topoAc.selectItem(node);
                                    if (topoModal) topoModal.style.display = 'none';
                                });
                                row.appendChild(selBtn);
                            }
                            targetContainer.appendChild(row);
                        }
                    });
                });
        }

        if (openTopoBtn && topoModal && topoTreeContainer) {
            let topoLoaded = false;
            openTopoBtn.addEventListener('click', () => {
                topoModal.style.display = 'block';
                if (!topoLoaded) {
                    topoLoaded = true;
                    loadTopoTree(null, topoTreeContainer);
                }
            });
            if (closeTopoBtn) {
                closeTopoBtn.addEventListener('click', () => { topoModal.style.display = 'none'; });
            }
        }
    });
})();
