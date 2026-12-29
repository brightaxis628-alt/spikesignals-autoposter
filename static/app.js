document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('unifiedForm');
    
    // Mode Tab Elements
    const modeTabs = document.querySelectorAll('.mode-tab-btn');
    const fetchSection = document.getElementById('fetchSection');
    const uploadSection = document.getElementById('uploadSection');
    const aiSection = document.getElementById('aiSection');
    const detailsSection = document.getElementById('detailsSection');
    
    // Platform Source Filter Pills (YouTube, Instagram, TikTok)
    const sourcePills = document.querySelectorAll('.source-pill');
    let selectedPlatformSource = 'youtube';

    sourcePills.forEach(pill => {
        pill.addEventListener('click', () => {
            sourcePills.forEach(p => p.classList.remove('active'));
            pill.classList.add('active');
            selectedPlatformSource = pill.getAttribute('data-platform');
            
            // If user already typed something or wants to see trending for this app, trigger quick search
            performSearch(false);
        });
    });

    // Search & Fetch Elements
    const searchInput = document.getElementById('searchInput');
    const searchBtn = document.getElementById('searchBtn');
    const searchBtnText = document.getElementById('searchBtnText');
    const searchLoader = document.getElementById('searchLoader');
    const videoResultsContainer = document.getElementById('videoResultsContainer');
    const videoGrid = document.getElementById('videoGrid');
    const resultsCount = document.getElementById('resultsCount');
    const videoUrlInput = document.getElementById('videoUrl');

    // Selected Video Banner
    const selectedVideoBanner = document.getElementById('selectedVideoBanner');
    const selectedThumb = document.getElementById('selectedThumb');
    const selectedTitle = document.getElementById('selectedTitle');
    const selectedAuthor = document.getElementById('selectedAuthor');

    // Details / Copywriting Inputs
    const titleInput = document.getElementById('title');
    const descInput = document.getElementById('description');
    const captionInput = document.getElementById('caption');
    const regenerateCopyBtn = document.getElementById('regenerateCopyBtn');
    const autoMakeAlert = document.getElementById('autoMakeAlert');

    // Watermark & Custom Logo Elements
    const activeLogoPreview = document.getElementById('activeLogoPreview');
    const customLogoInput = document.getElementById('customLogoInput');
    const uploadLogoBtn = document.getElementById('uploadLogoBtn');
    const resetLogoBtn = document.getElementById('resetLogoBtn');
    const logoStatusText = document.getElementById('logoStatusText');
    const logoPositionInput = document.getElementById('logoPositionInput');
    const customLogoPathInput = document.getElementById('customLogoPathInput');
    const positionBtns = document.querySelectorAll('.position-btn');

    // AI & Other Inputs
    const searchHeadingInput = document.getElementById('searchHeading');
    const publicBaseUrlInput = document.getElementById('publicBaseUrl');

    // Drag and Drop Elements
    const dropZone = document.getElementById('dropZone');
    const fileInput = document.getElementById('videoFile');
    const filePreview = document.getElementById('filePreview');
    const fileName = document.getElementById('fileName');
    const removeBtn = document.getElementById('removeFile');

    // Submit & Console
    const submitBtn = document.getElementById('submitBtn');
    const btnText = document.querySelector('.btn-text');
    const loader = document.querySelector('.loader');
    const consoleEl = document.getElementById('console');
    const consoleOutput = document.getElementById('consoleOutput');

    let currentMode = 'fetch'; // 'fetch' | 'upload' | 'ai'
    let selectedFile = null;
    let selectedVideoData = null;
    let lastSearchQuery = null;
    let lastSearchPlatform = null;
    let currentSearchOffset = 0;

    // Distinct isolated states for each mode so Manual Upload NEVER leaks Trending content
    let trendingState = {
        videoData: null,
        title: '',
        desc: '',
        caption: '',
        videoUrl: ''
    };

    let manualState = {
        file: null,
        savedServerFilename: null,
        title: '',
        desc: '',
        caption: ''
    };
    let activeAnalyzePromise = null;

    const TRENDING_HINT = `<i class="fa-solid fa-hand-pointer"></i> Search & select a trending video above (or paste a link) — title, description & caption are auto-crafted from it.`;
    const MANUAL_HINT = `<i class="fa-solid fa-cloud-arrow-up"></i> Drop a video file above — title, description & caption are auto-crafted from the video.`;

    function showModeHint(mode) {
        if (!autoMakeAlert) return;
        autoMakeAlert.classList.remove('hidden');
        autoMakeAlert.innerHTML = mode === 'upload' ? MANUAL_HINT : TRENDING_HINT;
    }

    // Initial state on page load: Trending tab guidance (never upload wording)
    showModeHint('fetch');

    // Dual YouTube Account Selector Toggle & Live Status Sync
    const ytMainCheckbox = document.getElementById('youtubeMainCheckbox') || document.querySelector('input[name="platforms"][value="youtube"]');
    const ytChannelSelector = document.getElementById('youtubeChannelSelector');
    const ytMainBadge = document.getElementById('youtubeMainBadge') || document.querySelector('.platform-card.youtube .account-badge');

    function updateYtSelectorVisibility() {
        if (!ytChannelSelector || !ytMainCheckbox) return;
        if (ytMainCheckbox.checked) {
            ytChannelSelector.classList.remove('hidden');
            const checkedYt = document.querySelectorAll('input[name="youtube_accounts"]:checked');
            if (checkedYt.length === 0) {
                const firstOpt = document.querySelector('input[name="youtube_accounts"]');
                if (firstOpt) firstOpt.checked = true;
            }
        } else {
            ytChannelSelector.classList.add('hidden');
        }
    }

    if (ytMainCheckbox) {
        ytMainCheckbox.addEventListener('change', updateYtSelectorVisibility);
        updateYtSelectorVisibility();
    }

    // Non-blocking platform connection health check (syncs Facebook, Threads & YouTube badges)
    (async function syncPlatformHealth() {
        try {
            const res = await fetch('/platform-status');
            const data = await res.json();
            if (data.status === 'success' && data.platforms) {
                // Sync Facebook & Threads connection state
                ['facebook', 'threads'].forEach(platKey => {
                    const pInfo = data.platforms[platKey];
                    const cb = document.getElementById(`${platKey}Checkbox`) || document.querySelector(`input[name="platforms"][value="${platKey}"]`);
                    const badge = document.getElementById(`${platKey}Badge`) || document.querySelector(`.platform-card.${platKey} .account-badge`);
                    if (!pInfo || !badge) return;
                    if (pInfo.connected) {
                        badge.innerHTML = `<i class="fa-solid fa-circle-check"></i> ${escapeHtml(pInfo.handle || 'Connected')}`;
                        badge.style.background = 'rgba(16, 185, 129, 0.14)';
                        badge.style.color = '#34d399';
                    } else {
                        if (cb) cb.checked = false;
                        badge.innerHTML = `<i class="fa-solid fa-clock-rotate-left"></i> Connect Pending`;
                        badge.style.background = 'rgba(245, 158, 11, 0.18)';
                        badge.style.color = '#fbbf24';
                        badge.title = pInfo.message || `Connect ${platKey} in Zernio and add ZERNIO_API_KEY_2`;
                    }
                });
            }
            if (data.status === 'success' && data.platforms && data.platforms.youtube) {
                const ytInfo = data.platforms.youtube;
                const accounts = ytInfo.accounts || {};

                ['brightaxis', 'copilot'].forEach(key => {
                    const acc = accounts[key];
                    const badge = document.getElementById(`ytBadge_${key}`);
                    const input = document.querySelector(`input[name="youtube_accounts"][value="${key}"]`);
                    if (!acc || !badge) return;
                    if (acc.connected) {
                        badge.innerHTML = `<i class="fa-solid fa-circle-check"></i> Connected`;
                        badge.style.background = 'rgba(16, 185, 129, 0.14)';
                        badge.style.color = '#34d399';
                    } else {
                        badge.innerHTML = `<i class="fa-solid fa-clock-rotate-left"></i> Needs Auth`;
                        badge.style.background = 'rgba(245, 158, 11, 0.18)';
                        badge.style.color = '#fbbf24';
                        badge.title = acc.message || 'Needs authorization';
                        if (input && ytInfo.connected) {
                            input.checked = false;
                        }
                    }
                });

                if (ytInfo.connected) {
                    const handles = ytInfo.connected_handles || [];
                    if (ytMainBadge) {
                        ytMainBadge.innerHTML = handles.length === 2
                            ? `<i class="fa-solid fa-circle-check"></i> 2 Channels Ready`
                            : `<i class="fa-solid fa-circle-check"></i> ${handles[0] || 'Connected'}`;
                    }
                    // Ensure at least one connected account is checked
                    const anyChecked = document.querySelectorAll('input[name="youtube_accounts"]:checked');
                    if (anyChecked.length === 0) {
                        const firstConnectedKey = Object.keys(accounts).find(k => accounts[k] && accounts[k].connected);
                        if (firstConnectedKey) {
                            const inp = document.querySelector(`input[name="youtube_accounts"][value="${firstConnectedKey}"]`);
                            if (inp) inp.checked = true;
                        }
                    }
                } else {
                    if (ytMainCheckbox) ytMainCheckbox.checked = false;
                    updateYtSelectorVisibility();
                    if (ytMainBadge) {
                        ytMainBadge.innerHTML = `<i class="fa-solid fa-clock-rotate-left"></i> Setup Pending`;
                        ytMainBadge.style.background = 'rgba(245, 158, 11, 0.18)';
                        ytMainBadge.style.color = '#fbbf24';
                        ytMainBadge.title = 'Tap to view @BrightAxisCo & @MyInterviewCopilot channels';
                    }
                }
            }
        } catch (err) {
            console.warn('Platform status check skipped:', err);
        }
    })();

    // --- Mode Tab Switching ---
    modeTabs.forEach(tab => {
        tab.addEventListener('click', () => {
            // 1. Save current active mode's inputs before switching
            if (currentMode === 'fetch') {
                trendingState.title = titleInput ? titleInput.value : '';
                trendingState.desc = descInput ? descInput.value : '';
                trendingState.caption = captionInput ? captionInput.value : '';
                trendingState.videoUrl = videoUrlInput ? videoUrlInput.value : '';
                trendingState.videoData = selectedVideoData;
            } else if (currentMode === 'upload') {
                manualState.title = titleInput ? titleInput.value : '';
                manualState.desc = descInput ? descInput.value : '';
                manualState.caption = captionInput ? captionInput.value : '';
                manualState.file = selectedFile;
            }

            modeTabs.forEach(t => t.classList.remove('active'));
            tab.classList.add('active');
            currentMode = tab.getAttribute('data-mode');

            if (fetchSection) fetchSection.classList.add('hidden');
            if (uploadSection) uploadSection.classList.add('hidden');
            if (aiSection) aiSection.classList.add('hidden');

            if (currentMode === 'fetch') {
                if (fetchSection) fetchSection.classList.remove('hidden');
                if (detailsSection) detailsSection.classList.remove('hidden');
                btnText.innerHTML = `Brand Logo & Auto-Publish <i class="fa-solid fa-rocket"></i>`;

                // Restore trending state
                if (trendingState.videoData && selectedVideoBanner) {
                    selectedVideoData = trendingState.videoData;
                    selectedVideoBanner.classList.remove('hidden');
                    if (selectedTitle) selectedTitle.textContent = trendingState.videoData.title;
                    if (selectedAuthor) selectedAuthor.textContent = `${trendingState.videoData.uploader || 'Trending Creator'} • ${trendingState.videoData.platform ? trendingState.videoData.platform.toUpperCase() : 'VIDEO'}`;
                    if (selectedThumb) selectedThumb.src = trendingState.videoData.thumbnail || '';
                    if (videoUrlInput) videoUrlInput.value = trendingState.videoUrl || trendingState.videoData.url;
                    if (titleInput) titleInput.value = trendingState.title;
                    if (descInput) descInput.value = trendingState.desc;
                    if (captionInput) captionInput.value = trendingState.caption;
                    if (autoMakeAlert) {
                        autoMakeAlert.classList.remove('hidden');
                        autoMakeAlert.innerHTML = `<i class="fa-solid fa-sparkles"></i> Lines, captions & hashtags crafted based on video!`;
                    }
                } else {
                    selectedVideoData = null;
                    if (selectedVideoBanner) selectedVideoBanner.classList.add('hidden');
                    if (videoUrlInput) videoUrlInput.value = trendingState.videoUrl || '';
                    if (titleInput) { titleInput.value = trendingState.title || ''; titleInput.placeholder = 'Catchy title for YouTube & TikTok...'; }
                    if (descInput) descInput.value = trendingState.desc || '';
                    if (captionInput) captionInput.value = trendingState.caption || '';
                    showModeHint('fetch');
                }
            } else if (currentMode === 'upload') {
                if (uploadSection) uploadSection.classList.remove('hidden');
                if (detailsSection) detailsSection.classList.remove('hidden');
                btnText.innerHTML = `Process & Publish <i class="fa-solid fa-rocket"></i>`;

                // Clean state for manual upload - NEVER show trending video content!
                if (manualState.file) {
                    selectedFile = manualState.file;
                    if (filePreview) filePreview.classList.remove('hidden');
                    if (dropZone) dropZone.classList.add('hidden');
                    if (fileName) fileName.textContent = manualState.file.name;
                    if (titleInput) titleInput.value = manualState.title;
                    if (descInput) descInput.value = manualState.desc;
                    if (captionInput) captionInput.value = manualState.caption;
                    if (autoMakeAlert) {
                        autoMakeAlert.classList.remove('hidden');
                        autoMakeAlert.innerHTML = `<i class="fa-solid fa-circle-check"></i> Video loaded: <strong>${escapeHtml(manualState.file.name)}</strong>.`;
                    }
                } else {
                    selectedFile = null;
                    if (filePreview) filePreview.classList.add('hidden');
                    if (dropZone) dropZone.classList.remove('hidden');
                    if (titleInput) {
                        titleInput.value = '';
                        titleInput.placeholder = 'Enter video title or drop a file above to auto-craft copy...';
                    }
                    if (descInput) {
                        descInput.value = '';
                        descInput.placeholder = 'YouTube & TikTok description with hashtags will appear here...';
                    }
                    if (captionInput) {
                        captionInput.value = '';
                        captionInput.placeholder = 'Instagram caption with hooks and hashtags will appear here...';
                    }
                    showModeHint('upload');
                }
            } else if (currentMode === 'ai') {
                if (aiSection) aiSection.classList.remove('hidden');
                if (detailsSection) detailsSection.classList.add('hidden');
                btnText.innerHTML = `Generate & Publish <i class="fa-solid fa-wand-magic-sparkles"></i>`;
            }
        });
    });

    // --- 1. SEARCH TRENDING VIDEOS BY WORDS & PLATFORM ---
    searchBtn.addEventListener('click', (e) => {
        if (e) e.preventDefault();
        performSearch(true);
    });
    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            e.stopPropagation();
            performSearch(true);
        }
    });

    async function performSearch(fromUserClick = true) {
        const query = searchInput.value.trim();

        // Check if user entered a direct URL in search input
        if (query.startsWith('http://') || query.startsWith('https://')) {
            videoUrlInput.value = query;
            handleDirectUrl(query);
            return;
        }

        const normalizedQuery = query.toLowerCase();
        const normalizedPlatform = selectedPlatformSource.toLowerCase();

        if (fromUserClick && normalizedQuery === lastSearchQuery && normalizedPlatform === lastSearchPlatform) {
            // User clicked Fetch Trending again on the SAME topic -> Rotate to NEXT 6 fresh videos!
            currentSearchOffset += 6;
        } else {
            lastSearchQuery = normalizedQuery;
            lastSearchPlatform = normalizedPlatform;
            currentSearchOffset = 0;
        }

        searchBtn.disabled = true;
        searchBtnText.classList.add('hidden');
        searchLoader.classList.remove('hidden');
        videoResultsContainer.classList.remove('hidden');
        
        const platformName = selectedPlatformSource.toUpperCase();
        videoGrid.innerHTML = `
            <div style="grid-column: 1/-1; text-align: center; padding: 2.5rem 1rem; color: var(--text-muted);">
                <i class="fa-solid fa-spinner fa-spin" style="font-size: 1.5rem; margin-bottom: 0.8rem; color: var(--accent);"></i>
                <p>Fetching top trending videos from <strong>${platformName}</strong>${query ? ` for "${query}"` : ''}...</p>
            </div>
        `;

        try {
            const endpoint = `/search-trending?query=${encodeURIComponent(query)}&platform=${encodeURIComponent(selectedPlatformSource)}&max_results=6&offset=${currentSearchOffset}`;
            const res = await fetch(endpoint);
            const data = await res.json();

            if (data.status !== 'success' || !data.videos || data.videos.length === 0) {
                resultsCount.textContent = `Found 0 videos on ${platformName}`;
                videoGrid.innerHTML = `
                    <div style="grid-column: 1/-1; text-align: center; padding: 2.5rem 1rem; color: var(--text-muted);">
                        <i class="fa-regular fa-folder-open" style="font-size: 1.8rem; margin-bottom: 0.5rem; display: block;"></i>
                        No trending videos found. Try different words or paste a direct video link!
                    </div>
                `;
                return;
            }

            const batchNum = Math.floor(currentSearchOffset / 6) + 1;
            resultsCount.innerHTML = `Found ${data.videos.length} videos on ${platformName} &bull; <span style="color:#a78bfa; font-weight: 500;">Batch #${batchNum} (click 'Fetch Trending' for next 6)</span>`;
            renderVideoCards(data.videos);

        } catch (err) {
            videoGrid.innerHTML = `<div style="grid-column: 1/-1; color: #ef4444; padding: 1rem;">Failed to fetch videos: ${err.message}</div>`;
        } finally {
            searchBtn.disabled = false;
            searchBtnText.classList.remove('hidden');
            searchLoader.classList.add('hidden');
        }
    }

    function renderVideoCards(videos) {
        videoGrid.innerHTML = '';
        videos.forEach((video) => {
            const card = document.createElement('div');
            card.className = 'video-card';

            const durationStr = formatDuration(video.duration);
            const thumbUrl = video.thumbnail || 'https://via.placeholder.com/320x180?text=Trending+Video';

            // Determine badge style
            let badgeClass = 'badge-yt';
            let badgeIcon = 'fa-brands fa-youtube';
            let badgeLabel = 'YouTube';

            const plat = (video.platform || '').toLowerCase();
            if (plat === 'instagram') {
                badgeClass = 'badge-ig';
                badgeIcon = 'fa-brands fa-instagram';
                badgeLabel = 'Reels';
            } else if (plat === 'tiktok') {
                badgeClass = 'badge-tk';
                badgeIcon = 'fa-brands fa-tiktok';
                badgeLabel = 'TikTok';
            } else {
                if (video.content_type === 'Short' || (video.duration && video.duration <= 95)) {
                    badgeClass = 'badge-yt';
                    badgeIcon = 'fa-brands fa-youtube';
                    badgeLabel = 'Shorts';
                } else {
                    badgeClass = 'badge-yt';
                    badgeIcon = 'fa-brands fa-youtube';
                    badgeLabel = 'YouTube';
                }
            }

            card.innerHTML = `
                <div class="video-card-thumb-wrapper">
                    <img src="${thumbUrl}" alt="Thumbnail" class="video-card-thumb" referrerpolicy="no-referrer" onerror="this.src='https://via.placeholder.com/320x180?text=Video'">
                    <span class="video-card-platform-badge ${badgeClass}"><i class="${badgeIcon}"></i> ${badgeLabel}</span>
                    ${durationStr ? `<span class="video-card-duration">${durationStr}</span>` : ''}
                </div>
                <div class="video-card-body">
                    <div>
                        <div class="video-card-title" title="${escapeHtml(video.title)}">${escapeHtml(video.title)}</div>
                        <div class="video-card-uploader"><i class="fa-solid fa-circle-user"></i> ${escapeHtml(video.uploader || 'Creator')}</div>
                    </div>
                    <div class="video-card-actions">
                        <button type="button" class="select-card-btn">
                            <i class="fa-solid fa-check"></i> Select Video
                        </button>
                        <a href="${video.url}" target="_blank" rel="noopener noreferrer" class="watch-card-btn" title="Open and watch video in new tab" onclick="event.stopPropagation();">
                            <i class="fa-solid fa-arrow-up-right-from-square"></i> Watch
                        </a>
                    </div>
                </div>
            `;

            card.addEventListener('click', () => {
                document.querySelectorAll('.video-card').forEach(c => {
                    c.classList.remove('selected');
                    const btn = c.querySelector('.select-card-btn');
                    if (btn) btn.innerHTML = `<i class="fa-solid fa-check"></i> Select Video`;
                });
                card.classList.add('selected');
                const btn = card.querySelector('.select-card-btn');
                if (btn) btn.innerHTML = `<i class="fa-solid fa-circle-check"></i> Selected`;
                selectVideo(video);
            });

            videoGrid.appendChild(card);
        });
    }

    function formatDuration(sec) {
        if (!sec || isNaN(sec)) return '';
        var h = Math.floor(sec / 3600);
        var m = Math.floor((sec % 3600) / 60);
        var s = Math.floor(sec % 60);
        var sStr = s < 10 ? '0' + s : '' + s;
        if (h > 0) {
            var mStr = m < 10 ? '0' + m : '' + m;
            return h + ':' + mStr + ':' + sStr;
        }
        return m + ':' + sStr;
    }

    function escapeHtml(text) {
        return text ? text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;") : '';
    }

    // --- 2. SELECT VIDEO & AUTOMAKE CAPTIONS & LINES ---
    async function selectVideo(video) {
        selectedVideoData = video;
        videoUrlInput.value = video.url;

        // Show Preview Banner
        selectedThumb.src = video.thumbnail || '';
        selectedTitle.textContent = video.title || 'Selected Video';
        selectedAuthor.textContent = `${video.uploader || 'Trending Creator'} • ${video.platform ? video.platform.toUpperCase() : 'VIDEO'}`;
        selectedVideoBanner.classList.remove('hidden');

        // Update Watch Link Button
        const selectedVideoLink = document.getElementById('selectedVideoLink');
        if (selectedVideoLink) {
            selectedVideoLink.href = video.url;
            selectedVideoLink.style.display = 'inline-flex';
        }

        // Automake captions, title and hashtags strictly based on video context
        await autoMakeCopy(video.title, searchInput.value.trim(), video.description || "", video.uploader || "");
    }

    // Direct URL input listener
    videoUrlInput.addEventListener('change', () => {
        const val = videoUrlInput.value.trim();
        if (val) {
            handleDirectUrl(val);
        }
    });

    async function handleDirectUrl(url) {
        selectedThumb.src = '';
        selectedTitle.textContent = "Reading video details...";
        selectedAuthor.textContent = url;
        selectedVideoBanner.classList.remove('hidden');
        if (autoMakeAlert) {
            autoMakeAlert.classList.remove('hidden');
            autoMakeAlert.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Reading the original video title from the link...`;
        }

        // Look up the real title / uploader of the pasted link so copy is based on the actual video
        try {
            const platformGuess = url.includes('instagram.com') ? 'instagram' : (url.includes('tiktok.com') ? 'tiktok' : 'youtube');
            const res = await fetch(`/search-trending?query=${encodeURIComponent(url)}&platform=${platformGuess}&max_results=1`);
            const json = await res.json();
            if (json.status === 'success' && json.videos && json.videos.length > 0) {
                const info = json.videos[0];
                info.url = info.url || url;
                await selectVideo(info);
                return;
            }
        } catch (e) {
            console.warn('Direct URL lookup failed:', e);
        }

        // Could not read metadata: keep link, ask user for a title instead of inventing generic copy
        selectedVideoData = { url: url, title: '', uploader: '', platform: '' };
        selectedTitle.textContent = "Direct Video Link";
        titleInput.value = '';
        descInput.value = '';
        captionInput.value = '';
        titleInput.placeholder = 'Could not read the video title - type the topic/title here, then click "Auto-Make Copy"';
        if (autoMakeAlert) {
            autoMakeAlert.classList.remove('hidden');
            autoMakeAlert.innerHTML = `<i class="fa-solid fa-circle-info"></i> Type the video title above and click "Auto-Make Copy".`;
        }
    }

    // --- 3. AUTO-CRAFT CAPTIONS, TITLE & LINES ---
    regenerateCopyBtn.addEventListener('click', () => {
        if (currentMode === 'upload') {
            const titleVal = titleInput.value.trim() || (selectedFile ? selectedFile.name : '');
            if (!titleVal) {
                alert('Please drop a video file or type a title first.');
                return;
            }
            autoMakeCopy(titleVal, searchInput.value.trim(), '', '', selectedFile ? selectedFile.name : '');
            return;
        }
        // Trending: base new copy on the original video title, not on the previously generated one
        const titleVal = (selectedVideoData && selectedVideoData.title) ? selectedVideoData.title : titleInput.value.trim();
        if (!titleVal) {
            alert('Please select a video (or type a title) first.');
            return;
        }
        const descVal = selectedVideoData ? (selectedVideoData.description || "") : "";
        const uploaderVal = selectedVideoData ? (selectedVideoData.uploader || "") : "";
        autoMakeCopy(titleVal, searchInput.value.trim(), descVal, uploaderVal);
    });

    function writeCopyForMode(mode, title, desc, caption) {
        if (mode === currentMode) {
            titleInput.value = title;
            descInput.value = desc;
            captionInput.value = caption;
        } else if (mode === 'fetch') {
            trendingState.title = title; trendingState.desc = desc; trendingState.caption = caption;
        } else if (mode === 'upload') {
            manualState.title = title; manualState.desc = desc; manualState.caption = caption;
        }
    }

    async function autoMakeCopy(titleText, topicText = "", descText = "", uploaderText = "", videoFilename = "") {
        if (!titleText && !videoFilename) return;
        const requestMode = currentMode;

        autoMakeAlert.classList.remove('hidden');
        autoMakeAlert.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Auto-crafting content strictly based on video context...`;

        try {
            const res = await fetch('/auto-make-copy', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    title: titleText || "",
                    topic: topicText,
                    description: descText,
                    uploader: uploaderText,
                    // Only Manual Upload may reference the uploaded file
                    video_filename: requestMode === 'upload' ? (videoFilename || (selectedFile ? selectedFile.name : "")) : ""
                })
            });

            const json = await res.json();
            if (json.status === 'success' && json.data) {
                writeCopyForMode(requestMode, json.data.title || titleText, json.data.description || '', json.data.caption || '');
                if (requestMode === currentMode) {
                    autoMakeAlert.innerHTML = `<i class="fa-solid fa-sparkles"></i> Lines, captions & hashtags crafted based on video!`;
                }
            } else {
                throw new Error(json.message || 'Copy generation failed');
            }
        } catch (e) {
            console.error(e);
            if (requestMode === currentMode) {
                autoMakeAlert.classList.remove('hidden');
                autoMakeAlert.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> Could not generate copy right now. Click "Auto-Make Copy" to retry.`;
            }
        }
    }

    // --- Drag and Drop File Upload ---
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
        }, false);
    });

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.add('dragover'), false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.remove('dragover'), false);
    });

    dropZone.addEventListener('drop', (e) => {
        const files = e.dataTransfer.files;
        handleFiles(files);
    });

    dropZone.addEventListener('click', () => {
        fileInput.click();
    });

    fileInput.addEventListener('change', function() {
        handleFiles(this.files);
    });

    function isGenericExportName(name) {
        return /(whats\s*app\s*video|screen\s*recording|untitled|vid_\d+|img_\d+|pxl_\d+|\d{4}[-_]\d{2}[-_]\d{2}|at\s+\d{1,2}[\.:]\d{2}[\.:]\d{2}|video_\d+|mov_\d+)/i.test(name);
    }

    function handleFiles(files) {
        if (files.length > 0) {
            const file = files[0];
            if (file.type.startsWith('video/')) {
                selectedFile = file;
                manualState.file = file;
                manualState.savedServerFilename = null;
                fileName.textContent = file.name;
                dropZone.classList.add('hidden');
                filePreview.classList.remove('hidden');

                const isGeneric = isGenericExportName(file.name);
                const currentTopic = searchInput ? searchInput.value.trim() : 'trading';

                if (isGeneric) {
                    titleInput.value = '';
                    titleInput.placeholder = '🔍 Inspecting video frames with Multimodal AI...';
                    descInput.value = '';
                    descInput.placeholder = 'Analyzing visual scenes and generating hashtags...';
                    captionInput.value = '';
                    captionInput.placeholder = 'Crafting high-converting Instagram caption...';
                    if (autoMakeAlert) {
                        autoMakeAlert.classList.remove('hidden');
                        autoMakeAlert.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles fa-spin"></i> <strong>Multimodal AI</strong> is inspecting video frames to see what is happening...`;
                    }
                } else {
                    let cleanName = file.name.replace(/\.[^/.]+$/, "");
                    cleanName = cleanName.replace(/[\_\-]+(real|\d+s|final|v\d+|\d+p|cut|edit).*$/i, "");
                    cleanName = cleanName.replace(/[_\-]+/g, " ");
                    cleanName = cleanName.replace(/([a-z])([A-Z])/g, '$1 $2').trim();
                    titleInput.value = cleanName;
                    if (autoMakeAlert) {
                        autoMakeAlert.classList.remove('hidden');
                        autoMakeAlert.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles fa-spin"></i> Video loaded: <strong>${escapeHtml(file.name)}</strong>. Inspecting video scenes with Multimodal AI...`;
                    }
                }

                // Analyze video frames directly with backend Multimodal Vision (also caches upload on server!)
                const formData = new FormData();
                formData.append('file', file);
                formData.append('topic', currentTopic);

                const thisPromise = fetch('/analyze-video-content', {
                    method: 'POST',
                    body: formData
                })
                .then(res => res.json())
                .then(json => {
                    if (selectedFile === file || manualState.file === file) {
                        if (json.saved_filename) {
                            manualState.savedServerFilename = json.saved_filename;
                        }
                    }
                    if (json.status === 'success' && json.data) {
                        if (selectedFile !== file && manualState.file !== file) return; // file was removed/replaced
                        writeCopyForMode('upload', json.data.title || '', json.data.description || '', json.data.caption || '');
                        if (autoMakeAlert && currentMode === 'upload') {
                            autoMakeAlert.classList.remove('hidden');
                            autoMakeAlert.innerHTML = `<i class="fa-solid fa-circle-check"></i> <strong>Visual Content Analyzed!</strong> Captions crafted from video scenes.`;
                        }
                    } else {
                        fallbackCopy();
                    }
                })
                .catch(err => {
                    console.warn("Visual inspection fallback:", err);
                    fallbackCopy();
                })
                .finally(() => {
                    if (activeAnalyzePromise === thisPromise) {
                        activeAnalyzePromise = null;
                    }
                });
                activeAnalyzePromise = thisPromise;

                function fallbackCopy() {
                    if (currentMode !== 'upload' || selectedFile !== file) return;
                    let fallbackTitle = titleInput.value.trim();
                    if (!fallbackTitle || isGeneric) {
                        fallbackTitle = (currentTopic && currentTopic !== 'trending') ? `${currentTopic.toUpperCase()} Strategy Breakdown` : "High-Probability Market Setup & Strategy";
                    }
                    autoMakeCopy(fallbackTitle, currentTopic);
                }
            } else {
                alert("Please select a valid MP4 or MOV video file.");
            }
        }
    }

    removeBtn.addEventListener('click', () => {
        selectedFile = null;
        activeAnalyzePromise = null;
        manualState = { file: null, savedServerFilename: null, title: '', desc: '', caption: '' };
        fileInput.value = '';
        dropZone.classList.remove('hidden');
        filePreview.classList.add('hidden');
        titleInput.value = '';
        descInput.value = '';
        captionInput.value = '';
        showModeHint(currentMode);
    });

    // --- Watermark Position Selector ---
    positionBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            positionBtns.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const pos = btn.getAttribute('data-pos');
            if (logoPositionInput) {
                logoPositionInput.value = pos;
            }
        });
    });

    // --- Custom Logo Upload & Reset ---
    if (uploadLogoBtn && customLogoInput) {
        uploadLogoBtn.addEventListener('click', () => {
            customLogoInput.click();
        });

        customLogoInput.addEventListener('change', async function() {
            if (!this.files || this.files.length === 0) return;
            const file = this.files[0];
            
            if (logoStatusText) {
                logoStatusText.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Uploading ${file.name}...`;
            }
            
            const formData = new FormData();
            formData.append('file', file);
            
            try {
                const res = await fetch('/upload-logo', {
                    method: 'POST',
                    body: formData
                });
                const data = await res.json();
                
                if (data.status === 'success') {
                    if (activeLogoPreview) activeLogoPreview.src = data.preview_url;
                    if (customLogoPathInput) customLogoPathInput.value = data.logo_path;
                    if (resetLogoBtn) resetLogoBtn.classList.remove('hidden');
                    if (logoStatusText) {
                        logoStatusText.innerHTML = `<span style="color: #34d399; font-weight: 600;"><i class="fa-solid fa-circle-check"></i> Custom logo active:</span> ${file.name}`;
                    }
                } else {
                    throw new Error(data.message || 'Failed to upload logo.');
                }
            } catch (err) {
                alert('Logo upload failed: ' + err.message);
                if (logoStatusText) {
                    logoStatusText.innerText = 'Error uploading custom logo. Reverted to default.';
                }
            }
        });
    }

    if (resetLogoBtn) {
        resetLogoBtn.addEventListener('click', () => {
            if (activeLogoPreview) activeLogoPreview.src = '/logos/logo.png';
            if (customLogoPathInput) customLogoPathInput.value = 'logos/logo.png';
            if (customLogoInput) customLogoInput.value = '';
            resetLogoBtn.classList.add('hidden');
            if (logoStatusText) {
                logoStatusText.innerText = 'Using default company logo (PNG with transparency recommended).';
            }
        });
    }

    // --- Logging Helper ---
    function log(message, type = 'info') {
        consoleEl.classList.remove('hidden');
        const now = new Date();
        const time = now.toLocaleTimeString([], { hour12: false });
        
        const div = document.createElement('div');
        div.className = 'log-entry';
        div.innerHTML = `<span class="log-time">[${time}]</span> <span class="log-${type}">${message}</span>`;
        
        consoleOutput.appendChild(div);
        consoleOutput.scrollTop = consoleOutput.scrollHeight;
    }

    // --- Form Submission & Publish Handling ---
    async function handlePublish(e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }

        const platformCheckboxes = document.querySelectorAll('input[name="platforms"]:checked');
        const platforms = Array.from(platformCheckboxes).map(cb => cb.value);

        if (platforms.length === 0) {
            alert("Please select at least one platform to publish to (Instagram, TikTok, or YouTube).");
            return;
        }

        let youtubeAccounts = [];
        if (platforms.includes('youtube')) {
            const ytChecked = document.querySelectorAll('input[name="youtube_accounts"]:checked');
            youtubeAccounts = Array.from(ytChecked).map(cb => cb.value);
            if (youtubeAccounts.length === 0) {
                alert("Please select which YouTube account to post to (@BrightAxisCo or @MyInterviewCopilot).");
                return;
            }
        }

        const publicBaseUrl = publicBaseUrlInput.value.trim();

        if (currentMode === 'fetch') {
            const url = videoUrlInput.value.trim();
            if (!url) {
                alert("Please search and select a video, or paste a video URL first.");
                return;
            }
        } else if (currentMode === 'upload') {
            if (!selectedFile) {
                alert("Please choose a video file to upload.");
                return;
            }
        } else if (currentMode === 'ai') {
            if (!searchHeadingInput.value.trim()) {
                alert("Please enter a trending topic or prompt for AI generation.");
                return;
            }
        }

        // Start Execution UI
        submitBtn.disabled = true;
        btnText.classList.add('hidden');
        loader.classList.remove('hidden');
        consoleOutput.innerHTML = '';

        try {
            const chosenPosition = (logoPositionInput && logoPositionInput.value) ? logoPositionInput.value : 'top-left';
            const chosenLogoPath = (customLogoPathInput && customLogoPathInput.value) ? customLogoPathInput.value : 'logos/logo.png';
            const posDisplay = chosenPosition.replace('-', ' ').toUpperCase();

            // MODE 1: FETCH URL, BRAND LOGO & AUTO-POST
            if (currentMode === 'fetch') {
                const url = videoUrlInput.value.trim();
                const videoTitle = titleInput.value.trim() || (selectedVideoData ? selectedVideoData.title : "Trending Video");
                
                log(`[1/3] Downloading original video stream from: ${url}...`, 'info');

                let stepCount = 1;
                const heartbeat = setInterval(() => {
                    stepCount++;
                    if (stepCount === 2) {
                        log(`[2/3] Adding watermark (${posDisplay}) with ultra-fast FFmpeg...`, 'info');
                    } else if (stepCount === 3) {
                        log(`[3/3] Uploading branded video to CDN and publishing to ${platforms.join(', ')}...`, 'info');
                    } else if (stepCount > 3) {
                        log(`Processing network publish on ${platforms.join(', ')}...`, 'info');
                    }
                }, 7000);

                const payload = {
                    url: url,
                    direct_url: (selectedVideoData && selectedVideoData.direct_video_url && selectedVideoData.url === url) ? selectedVideoData.direct_video_url : null,
                    title: videoTitle,
                    description: descInput.value.trim(),
                    caption: captionInput.value.trim(),
                    public_base_url: publicBaseUrl,
                    platforms: platforms,
                    youtube_accounts: youtubeAccounts,
                    logo_path: chosenLogoPath,
                    logo_position: chosenPosition
                };

                let res;
                try {
                    res = await fetch('/fetch-and-publish', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload)
                    });
                } finally {
                    clearInterval(heartbeat);
                }

                const data = await res.json();
                if (data.status !== 'success') {
                    throw new Error(data.message || "Failed during fetch & post process.");
                }

                log(`[2/3] Watermark branded on video (${posDisplay}): ${data.output_file}`, 'success');
                log(`[3/3] Publishing to platforms: ${platforms.join(', ')}...`, 'info');

                if (data.public_video_url_used) {
                    log(`Public video URL served at: ${data.public_video_url_used}`, 'info');
                }

                let okPlatforms = [];
                let failCount = 0;
                Object.entries(data.results).forEach(([platform, resData]) => {
                    if (resData.status === 'success') {
                        okPlatforms.push(platform.toUpperCase());
                        log(`[${platform.toUpperCase()}] Published successfully: ${resData.result}`, 'success');
                    } else {
                        failCount++;
                        log(`[${platform.toUpperCase()}] Error: ${resData.message}`, 'error');
                    }
                });

                if (okPlatforms.length > 0 && failCount === 0) {
                    log("🎉 Video fetched, branded with logo, captioned, and published successfully!", 'success');
                } else if (okPlatforms.length > 0) {
                    log(`✅ Published to ${okPlatforms.join(', ')} (${failCount} platform needs attention above).`, 'success');
                } else {
                    log("⚠️ Publishing failed on selected platforms. Please check errors above.", 'error');
                }
            }

            // MODE 2: MANUAL UPLOAD & PUBLISH
            else if (currentMode === 'upload') {
                const sizeMB = (selectedFile.size / (1024 * 1024)).toFixed(1);

                // Resilient fetch helper for mobile networks & Render spin-up
                async function fetchJsonResilient(url, makeOptions) {
                    for (let attempt = 1; attempt <= 2; attempt++) {
                        try {
                            const r = await fetch(url, makeOptions());
                            const text = await r.text();
                            try {
                                return JSON.parse(text);
                            } catch (_) {
                                throw new Error(`Server returned HTTP ${r.status}. Retrying may fix this.`);
                            }
                        } catch (netErr) {
                            if (attempt === 1) {
                                log(`Network hiccup detected — reconnecting to cloud server & retrying...`, 'info');
                                try { await fetch('/health', { cache: 'no-store' }); } catch (_) {}
                                await new Promise(res => setTimeout(res, 1500));
                            } else {
                                throw netErr;
                            }
                        }
                    }
                }

                // If initial /analyze-video-content upload is still in progress, wait for it instead of double-uploading!
                if (activeAnalyzePromise && !manualState.savedServerFilename) {
                    log(`[1/3] Finishing background upload of ${selectedFile.name} (${sizeMB} MB)...`, 'info');
                    try { await activeAnalyzePromise; } catch (_) {}
                }

                let uploadData = null;

                // Fast path: Reuse video already uploaded to server during file selection (0 MB duplicate mobile upload!)
                if (manualState.savedServerFilename) {
                    log(`[1/3] Branding already-uploaded video (${selectedFile.name}, ${sizeMB} MB) on server...`, 'info');
                    uploadData = await fetchJsonResilient('/process-video', () => {
                        const fd = new FormData();
                        fd.append('saved_filename', manualState.savedServerFilename);
                        fd.append('logo_path', chosenLogoPath);
                        fd.append('logo_position', chosenPosition);
                        return { method: 'POST', body: fd };
                    });
                }

                // Fallback path: Direct chunked upload if file was not cached on server yet
                if (!uploadData || uploadData.status === 'need_upload') {
                    // Check mobile browser still has read permission to the File (Android revokes after app switch)
                    try {
                        await selectedFile.slice(0, 32).arrayBuffer();
                    } catch (permErr) {
                        throw new Error("Mobile browser reset file access after switching apps — please tap '✕' next to the file name, select the video again, and tap Process & Publish.");
                    }

                    log(`[1/3] Uploading local file: ${selectedFile.name} (${sizeMB} MB)...`, 'info');
                    const procHeartbeat = setInterval(() => {
                        log(`Uploading & branding ${sizeMB} MB video (${posDisplay})...`, 'info');
                    }, 7000);
                    try {
                        uploadData = await fetchJsonResilient('/process-video', () => {
                            const fd = new FormData();
                            fd.append('file', selectedFile);
                            fd.append('logo_path', chosenLogoPath);
                            fd.append('logo_position', chosenPosition);
                            return { method: 'POST', body: fd };
                        });
                    } finally {
                        clearInterval(procHeartbeat);
                    }
                }

                if (!uploadData || uploadData.status !== 'success') {
                    throw new Error((uploadData && uploadData.message) || "Video processing failed.");
                }

                const outputFileName = uploadData.output_file;
                log(`[2/3] Video branded with logo (${posDisplay}). Saved as: ${outputFileName}`, 'success');
                log(`[3/3] Uploading branded video to CDN & publishing to: ${platforms.join(', ')}...`, 'info');

                const publishPayload = {
                    video_filename: outputFileName,
                    title: titleInput.value.trim() || selectedFile.name,
                    description: descInput.value.trim(),
                    caption: captionInput.value.trim(),
                    public_base_url: publicBaseUrl,
                    platforms: platforms,
                    youtube_accounts: youtubeAccounts
                };

                const uploadHeartbeat = setInterval(() => {
                    log(`Uploading ${sizeMB} MB video to CDN & publishing on ${platforms.join(', ')}...`, 'info');
                }, 8000);

                let publishData;
                try {
                    publishData = await fetchJsonResilient('/publish-all', () => ({
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(publishPayload)
                    }));
                } finally {
                    clearInterval(uploadHeartbeat);
                }

                if (!publishData || publishData.status !== 'success') {
                    throw new Error((publishData && publishData.message) || "Publishing failed.");
                }

                let okPlatforms = [];
                let failCount = 0;
                Object.entries(publishData.results).forEach(([platform, resData]) => {
                    if (resData.status === 'success') {
                        okPlatforms.push(platform.toUpperCase());
                        log(`[${platform.toUpperCase()}] Published successfully: ${resData.result}`, 'success');
                    } else {
                        failCount++;
                        log(`[${platform.toUpperCase()}] Error: ${resData.message}`, 'error');
                    }
                });

                if (okPlatforms.length > 0 && failCount === 0) {
                    log("🎉 Video branded and published successfully!", 'success');
                } else if (okPlatforms.length > 0) {
                    log(`✅ Published to ${okPlatforms.join(', ')} (${failCount} platform needs attention above).`, 'success');
                } else {
                    log("⚠️ Publishing failed on selected platforms. Please check errors above.", 'error');
                }
            }

            // MODE 3: AI GENERATOR
            else if (currentMode === 'ai') {
                const heading = searchHeadingInput.value.trim();
                log(`[1/3] Generating tailored AI video prompts for "${heading}"...`, 'info');
                
                const aiPayload = {
                    search_heading: heading,
                    public_base_url: publicBaseUrl,
                    platforms: platforms,
                    youtube_accounts: youtubeAccounts
                };

                const aiRes = await fetch('/generate-ai-media', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(aiPayload)
                });

                const aiData = await aiRes.json();
                if (aiData.status !== 'success') {
                    throw new Error(aiData.message || "AI generation failed.");
                }

                log(`[2/3] Generated Kling 3.0 videos and stamped top-left logo.`, 'success');
                log(`[3/3] Publishing results:`, 'info');

                Object.entries(aiData.results).forEach(([platform, resData]) => {
                    if (resData.status === 'success') {
                        log(`[${platform.toUpperCase()}] AI Video Published: ${resData.result}`, 'success');
                    } else {
                        log(`[${platform.toUpperCase()}] Error: ${resData.message}`, 'error');
                    }
                });

                log("🎉 AI Video workflow complete!", 'success');
            }

        } catch (err) {
            log(`Error: ${err.message}`, 'error');
        } finally {
            submitBtn.disabled = false;
            btnText.classList.remove('hidden');
            loader.classList.add('hidden');
        }
    }

    submitBtn.addEventListener('click', handlePublish);
    form.addEventListener('submit', (e) => { e.preventDefault(); return false; });
});
