/**
 * TicketHive - Main Application Module
 * Handles global app functionality, navigation, and API requests
 * Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 19.1, 19.2, 19.3, 19.4
 */

const App = {
    /**
     * Initialize application
     */
    init() {
        this.updateNavigation();
        this.bindGlobalEvents();
    },

    /**
     * Update navigation based on authentication state
     * Shows different nav items for authenticated vs unauthenticated users
     * Requirements: 14.3 - Logout functionality in navigation
     */
    updateNavigation() {
        const authNav = document.getElementById('auth-nav');
        if (!authNav) return;

        if (Auth.isAuthenticated()) {
            // Show authenticated user navigation
            const user = Auth.getCurrentUser();
            const userEmail = user?.email || 'User';
            
            authNav.innerHTML = `
                <li><a href="${CONFIG.ROUTES.HOME}">Events</a></li>
                <li><a href="${CONFIG.ROUTES.ORDERS}">My Orders</a></li>
                <li><span style="color: var(--text-secondary);">${this.escapeHtml(userEmail)}</span></li>
                <li><a href="#" id="logout-btn" class="btn btn-secondary" style="padding: 0.5rem 1rem;">Logout</a></li>
            `;
            
            // Bind logout button click handler
            const logoutBtn = document.getElementById('logout-btn');
            if (logoutBtn) {
                logoutBtn.addEventListener('click', (e) => {
                    e.preventDefault();
                    // Requirement 14.3: Clear tokens and redirect to login
                    Auth.logout();
                });
            }
        } else {
            // Show unauthenticated user navigation
            authNav.innerHTML = `
                <li><a href="${CONFIG.ROUTES.LOGIN}">Login</a></li>
                <li><a href="${CONFIG.ROUTES.REGISTER}">Register</a></li>
            `;
        }
    },

    /**
     * Bind global event listeners for forms
     */
    bindGlobalEvents() {
        // Handle AJAX form submissions
        document.querySelectorAll('form[data-ajax]').forEach(form => {
            form.addEventListener('submit', this.handleFormSubmit.bind(this));
        });
    },


    /**
     * Handle AJAX form submission for login and registration
     * Requirements: 14.1, 14.2, 14.4, 14.5
     * @param {Event} e - Form submit event
     */
    async handleFormSubmit(e) {
        e.preventDefault();
        const form = e.target;
        const submitBtn = form.querySelector('button[type="submit"]');
        const originalText = submitBtn?.textContent;

        try {
            // Show loading state
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerHTML = '<span class="loading"></span> Processing...';
            }

            const formData = new FormData(form);
            const data = Object.fromEntries(formData.entries());
            
            // Form-specific handling based on action
            const action = form.dataset.action;
            
            if (action === 'login') {
                // Requirement 14.1, 14.2: Login with email/password, store tokens
                await Auth.login(data.email, data.password);
                this.showMessage('Login successful! Redirecting...', 'success');
                // Redirect to home page after successful login
                setTimeout(() => {
                    window.location.href = CONFIG.ROUTES.HOME;
                }, 500);
            } else if (action === 'register') {
                // Requirement 14.4, 14.5: Register and redirect to login
                await Auth.register(data.email, data.password);
                this.showMessage('Registration successful! Redirecting to login...', 'success');
                // Redirect to login page with success message
                setTimeout(() => {
                    window.location.href = CONFIG.ROUTES.LOGIN + '?registered=true';
                }, 1500);
            }
        } catch (error) {
            // Show error message to user
            this.showMessage(error.message, 'error');
            
            // Re-enable submit button
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.textContent = originalText;
            }
        }
    },

    /**
     * Show message to user with visual feedback
     * Requirements: 14.2, 14.5, 19.4 - Visual feedback for success/error
     * @param {string} message - Message to display
     * @param {string} type - Message type: 'success', 'error', 'info'
     */
    showMessage(message, type = 'info') {
        const container = document.getElementById('message-container');
        if (!container) return;

        // Clear any existing messages
        container.innerHTML = '';

        // Create message element
        const messageEl = document.createElement('div');
        messageEl.className = `message message-${type}`;
        messageEl.textContent = message;
        container.appendChild(messageEl);

        // Auto-hide success messages after 5 seconds
        if (type === 'success') {
            setTimeout(() => {
                messageEl.remove();
            }, 5000);
        }
    },

    /**
     * Make authenticated API request with automatic token refresh
     * @param {string} endpoint - API endpoint path
     * @param {Object} options - Fetch options
     * @returns {Promise<Object>} Response data
     */
    async apiRequest(endpoint, options = {}) {
        const headers = {
            'Content-Type': 'application/json',
            ...Auth.getAuthHeader(),
            ...options.headers
        };

        const response = await fetch(`${CONFIG.API_BASE_URL}${endpoint}`, {
            ...options,
            headers
        });

        // Handle 401 - try to refresh token
        if (response.status === 401 && Auth.getRefreshToken()) {
            try {
                await Auth.refreshAccessToken();
                // Retry request with new token
                return this.apiRequest(endpoint, options);
            } catch {
                // Refresh failed, logout user
                Auth.logout();
                return;
            }
        }

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.message || error.detail || 'Request failed');
        }

        return response.json();
    },


    /**
     * Load and display events on home page
     * Requirements: 19.1 - Display list of upcoming events with title, date, and available tickets
     * @param {number} page - Page number for pagination
     */
    async loadEvents(page = 1) {
        const container = document.getElementById('events-container');
        const paginationContainer = document.getElementById('pagination-container');
        if (!container) return;

        try {
            container.innerHTML = `
                <div class="loading-container">
                    <div class="loading"></div>
                    <p>Loading events...</p>
                </div>
            `;
            
            const data = await this.apiRequest(`/events?page=${page}&size=${CONFIG.DEFAULT_PAGE_SIZE}`);
            
            if (!data.items || data.items.length === 0) {
                container.innerHTML = `
                    <div class="empty-state">
                        <p>🎭 No events available at the moment.</p>
                        <p class="empty-state-subtitle">Check back later for upcoming events!</p>
                    </div>
                `;
                if (paginationContainer) paginationContainer.innerHTML = '';
                return;
            }

            // Render event cards - Requirements: 19.1
            container.innerHTML = data.items.map(event => this.renderEventCard(event)).join('');
            
            // Render pagination
            if (paginationContainer && data.pages > 1) {
                this.renderPagination(paginationContainer, data.page, data.pages);
            } else if (paginationContainer) {
                paginationContainer.innerHTML = '';
            }
        } catch (error) {
            container.innerHTML = `
                <div class="error-state">
                    <p class="message message-error">${this.escapeHtml(error.message)}</p>
                    <button class="btn btn-secondary" onclick="App.loadEvents()">Try Again</button>
                </div>
            `;
        }
    },

    /**
     * Render a single event card
     * Requirements: 19.1 - Display event with title, date, and available tickets
     * @param {Object} event - Event data
     * @returns {string} HTML string for event card
     */
    renderEventCard(event) {
        const eventDate = new Date(event.start_time);
        const formattedDate = eventDate.toLocaleDateString('en-US', {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        });
        const formattedTime = eventDate.toLocaleTimeString('en-US', {
            hour: '2-digit',
            minute: '2-digit'
        });
        
        const ticketStatus = event.available_tickets > 0 
            ? `<span class="tickets-available">${event.available_tickets} tickets available</span>`
            : `<span class="tickets-sold-out">Sold Out</span>`;
        
        return `
            <div class="event-card" data-event-id="${event.id}">
                <div class="event-card-body">
                    <h3 class="event-title">${this.escapeHtml(event.title)}</h3>
                    <div class="event-meta">
                        <p class="event-date">📅 ${formattedDate}</p>
                        <p class="event-time">🕐 ${formattedTime}</p>
                    </div>
                    <p class="event-price">💰 $${parseFloat(event.price).toFixed(2)}</p>
                    ${ticketStatus}
                    <a href="/event.html?id=${event.id}" class="btn btn-primary btn-block">View Details</a>
                </div>
            </div>
        `;
    },

    /**
     * Render pagination controls
     * @param {HTMLElement} container - Pagination container element
     * @param {number} currentPage - Current page number
     * @param {number} totalPages - Total number of pages
     */
    renderPagination(container, currentPage, totalPages) {
        let html = '';
        
        // Previous button
        if (currentPage > 1) {
            html += `<button class="btn btn-secondary pagination-btn" onclick="App.loadEvents(${currentPage - 1})">← Previous</button>`;
        }
        
        // Page numbers
        html += '<div class="pagination-pages">';
        for (let i = 1; i <= totalPages; i++) {
            if (i === currentPage) {
                html += `<span class="pagination-current">${i}</span>`;
            } else if (i === 1 || i === totalPages || (i >= currentPage - 2 && i <= currentPage + 2)) {
                html += `<button class="pagination-page" onclick="App.loadEvents(${i})">${i}</button>`;
            } else if (i === currentPage - 3 || i === currentPage + 3) {
                html += '<span class="pagination-ellipsis">...</span>';
            }
        }
        html += '</div>';
        
        // Next button
        if (currentPage < totalPages) {
            html += `<button class="btn btn-secondary pagination-btn" onclick="App.loadEvents(${currentPage + 1})">Next →</button>`;
        }
        
        container.innerHTML = html;
    },


    /**
     * Load and display event details
     * Requirements: 19.2 - Display event details with booking button
     * @param {string} eventId - Event UUID
     */
    async loadEventDetails(eventId) {
        const container = document.getElementById('event-detail-container');
        if (!container) return;

        try {
            container.innerHTML = `
                <div class="loading-container">
                    <div class="loading"></div>
                    <p>Loading event details...</p>
                </div>
            `;
            
            const event = await this.apiRequest(`/events/${eventId}`);
            container.innerHTML = this.renderEventDetail(event);
            
            // Load available tickets for booking
            await this.loadAvailableTickets(eventId);
            
        } catch (error) {
            container.innerHTML = `
                <div class="error-state">
                    <p class="message message-error">${this.escapeHtml(error.message)}</p>
                    <a href="/" class="btn btn-secondary">Back to Events</a>
                </div>
            `;
        }
    },

    /**
     * Render event detail view
     * Requirements: 19.2 - Display event details with booking button
     * @param {Object} event - Event data
     * @returns {string} HTML string for event detail
     */
    renderEventDetail(event) {
        const eventDate = new Date(event.start_time);
        const formattedDate = eventDate.toLocaleDateString('en-US', {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        });
        const formattedTime = eventDate.toLocaleTimeString('en-US', {
            hour: '2-digit',
            minute: '2-digit'
        });
        
        const isAvailable = event.available_tickets > 0;
        const ticketStatus = isAvailable 
            ? `<span class="tickets-available-large">${event.available_tickets} of ${event.total_tickets} tickets available</span>`
            : `<span class="tickets-sold-out-large">Sold Out</span>`;
        
        return `
            <div class="event-detail">
                <div class="event-detail-header">
                    <a href="/" class="back-link">← Back to Events</a>
                    <h1 class="event-detail-title">${this.escapeHtml(event.title)}</h1>
                </div>
                
                <div class="event-detail-body">
                    <div class="event-detail-info">
                        <div class="event-detail-meta">
                            <div class="meta-item">
                                <span class="meta-icon">📅</span>
                                <span class="meta-text">${formattedDate}</span>
                            </div>
                            <div class="meta-item">
                                <span class="meta-icon">🕐</span>
                                <span class="meta-text">${formattedTime}</span>
                            </div>
                            <div class="meta-item">
                                <span class="meta-icon">💰</span>
                                <span class="meta-text price">$${parseFloat(event.price).toFixed(2)} per ticket</span>
                            </div>
                        </div>
                        
                        ${event.description ? `
                            <div class="event-description">
                                <h3>About this event</h3>
                                <p>${this.escapeHtml(event.description)}</p>
                            </div>
                        ` : ''}
                        
                        <div class="ticket-status">
                            ${ticketStatus}
                        </div>
                    </div>
                    
                    <div class="event-detail-booking">
                        <div class="booking-card card">
                            <h3>Book Tickets</h3>
                            <div id="message-container"></div>
                            
                            ${isAvailable ? `
                                <div id="tickets-container" class="tickets-selection">
                                    <div class="loading"></div>
                                </div>
                                
                                <div class="booking-summary" id="booking-summary" style="display: none;">
                                    <div class="summary-row">
                                        <span>Selected tickets:</span>
                                        <span id="selected-count">0</span>
                                    </div>
                                    <div class="summary-row total">
                                        <span>Total:</span>
                                        <span id="total-price">$0.00</span>
                                    </div>
                                </div>
                                
                                <button id="book-btn" class="btn btn-primary btn-block" disabled onclick="App.bookTickets('${event.id}')">
                                    Select tickets to book
                                </button>
                            ` : `
                                <p class="sold-out-message">Sorry, this event is sold out.</p>
                                <a href="/" class="btn btn-secondary btn-block">Browse Other Events</a>
                            `}
                        </div>
                    </div>
                </div>
            </div>
        `;
    },


    /**
     * Load available tickets for an event
     * @param {string} eventId - Event UUID
     */
    async loadAvailableTickets(eventId) {
        const container = document.getElementById('tickets-container');
        if (!container) return;

        try {
            // Get event details to access tickets
            const event = await this.apiRequest(`/events/${eventId}`);
            
            // For now, we'll show a quantity selector since individual ticket selection
            // would require a separate tickets endpoint
            container.innerHTML = `
                <div class="ticket-quantity-selector">
                    <label for="ticket-quantity">Number of tickets:</label>
                    <div class="quantity-controls">
                        <button type="button" class="qty-btn" onclick="App.updateQuantity(-1, ${event.available_tickets}, ${event.price})">-</button>
                        <input type="number" id="ticket-quantity" value="1" min="1" max="${Math.min(event.available_tickets, 10)}" 
                               onchange="App.updateQuantity(0, ${event.available_tickets}, ${event.price})" readonly>
                        <button type="button" class="qty-btn" onclick="App.updateQuantity(1, ${event.available_tickets}, ${event.price})">+</button>
                    </div>
                    <p class="quantity-hint">Maximum 10 tickets per order</p>
                </div>
            `;
            
            // Initialize booking summary
            this.updateQuantity(0, event.available_tickets, event.price);
            
        } catch (error) {
            container.innerHTML = `<p class="message message-error">Failed to load tickets</p>`;
        }
    },

    /**
     * Update ticket quantity and booking summary
     * @param {number} delta - Change in quantity (-1, 0, or 1)
     * @param {number} maxTickets - Maximum available tickets
     * @param {number} price - Price per ticket
     */
    updateQuantity(delta, maxTickets, price) {
        const input = document.getElementById('ticket-quantity');
        const summary = document.getElementById('booking-summary');
        const selectedCount = document.getElementById('selected-count');
        const totalPrice = document.getElementById('total-price');
        const bookBtn = document.getElementById('book-btn');
        
        if (!input) return;
        
        let quantity = parseInt(input.value) || 1;
        quantity = Math.max(1, Math.min(quantity + delta, Math.min(maxTickets, 10)));
        input.value = quantity;
        
        // Update summary
        if (summary) summary.style.display = 'block';
        if (selectedCount) selectedCount.textContent = quantity;
        if (totalPrice) totalPrice.textContent = `$${(quantity * price).toFixed(2)}`;
        
        // Update button
        if (bookBtn) {
            bookBtn.disabled = false;
            bookBtn.textContent = `Book ${quantity} ticket${quantity > 1 ? 's' : ''}`;
        }
    },

    /**
     * Book tickets for an event
     * Requirements: 19.3 - Send booking request and display result
     * Requirements: 19.4 - Display user-friendly error message on failure
     * @param {string} eventId - Event UUID
     */
    async bookTickets(eventId) {
        // Check authentication
        if (!Auth.isAuthenticated()) {
            this.showMessage('Please login to book tickets', 'error');
            setTimeout(() => {
                window.location.href = CONFIG.ROUTES.LOGIN + '?redirect=' + encodeURIComponent(window.location.href);
            }, 1500);
            return;
        }

        const bookBtn = document.getElementById('book-btn');
        const quantity = parseInt(document.getElementById('ticket-quantity')?.value) || 1;
        
        try {
            // Show loading state
            if (bookBtn) {
                bookBtn.disabled = true;
                bookBtn.innerHTML = '<span class="loading"></span> Booking...';
            }
            
            // First, get available ticket IDs from the event
            const event = await this.apiRequest(`/events/${eventId}`);
            
            // We need to get ticket IDs - for now we'll request the booking
            // The backend should handle ticket selection
            const response = await this.apiRequest('/orders/book', {
                method: 'POST',
                body: JSON.stringify({
                    event_id: eventId,
                    quantity: quantity
                })
            });
            
            // Success - Requirements: 19.3
            this.showMessage(`Successfully booked ${quantity} ticket${quantity > 1 ? 's' : ''}! Redirecting to your orders...`, 'success');
            
            setTimeout(() => {
                window.location.href = CONFIG.ROUTES.ORDERS;
            }, 2000);
            
        } catch (error) {
            // Requirements: 19.4 - Display user-friendly error message
            let errorMessage = error.message;
            
            // Provide user-friendly messages for common errors
            if (error.message.includes('no longer available') || error.message.includes('409')) {
                errorMessage = 'Sorry, these tickets are no longer available. Someone else may have booked them. Please try selecting different tickets.';
            } else if (error.message.includes('temporarily unavailable') || error.message.includes('503')) {
                errorMessage = 'The booking service is temporarily busy. Please try again in a few seconds.';
            } else if (error.message.includes('401')) {
                errorMessage = 'Your session has expired. Please login again.';
                setTimeout(() => {
                    window.location.href = CONFIG.ROUTES.LOGIN;
                }, 2000);
            }
            
            this.showMessage(errorMessage, 'error');
            
            // Re-enable button
            if (bookBtn) {
                bookBtn.disabled = false;
                bookBtn.textContent = `Book ${quantity} ticket${quantity > 1 ? 's' : ''}`;
            }
            
            // Reload event to get updated availability
            await this.loadEventDetails(eventId);
        }
    },

    /**
     * Load and display user orders
     * @param {number} page - Page number for pagination
     */
    async loadOrders(page = 1) {
        const container = document.getElementById('orders-container');
        const paginationContainer = document.getElementById('pagination-container');
        if (!container) return;

        try {
            container.innerHTML = `
                <div class="loading-container">
                    <div class="loading"></div>
                    <p>Loading orders...</p>
                </div>
            `;
            
            const data = await this.apiRequest(`/orders?page=${page}&size=${CONFIG.DEFAULT_PAGE_SIZE}`);
            
            if (!data.items || data.items.length === 0) {
                container.innerHTML = `
                    <div class="empty-state">
                        <p>🎫 You haven't made any orders yet.</p>
                        <p class="empty-state-subtitle">Browse events and book your first tickets!</p>
                        <a href="/" class="btn btn-primary" style="margin-top: 1rem;">Browse Events</a>
                    </div>
                `;
                if (paginationContainer) paginationContainer.innerHTML = '';
                return;
            }

            container.innerHTML = data.items.map(order => this.renderOrderCard(order)).join('');
            
            // Render pagination
            if (paginationContainer && data.pages > 1) {
                this.renderOrdersPagination(paginationContainer, data.page, data.pages);
            } else if (paginationContainer) {
                paginationContainer.innerHTML = '';
            }
        } catch (error) {
            container.innerHTML = `
                <div class="error-state">
                    <p class="message message-error">${this.escapeHtml(error.message)}</p>
                    <button class="btn btn-secondary" onclick="App.loadOrders()">Try Again</button>
                </div>
            `;
        }
    },

    /**
     * Render a single order card
     * @param {Object} order - Order data
     * @returns {string} HTML string for order card
     */
    renderOrderCard(order) {
        const orderDate = new Date(order.created_at);
        const formattedDate = orderDate.toLocaleDateString('en-US', {
            year: 'numeric',
            month: 'long',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
        
        const statusClass = {
            'PENDING': 'status-pending',
            'PAID': 'status-paid',
            'CANCELLED': 'status-cancelled'
        }[order.status] || '';
        
        const ticketCount = order.items?.length || 0;
        
        return `
            <div class="order-card card" data-order-id="${order.id}">
                <div class="order-header">
                    <div class="order-info">
                        <span class="order-id">Order #${order.id.substring(0, 8)}...</span>
                        <span class="order-date">${formattedDate}</span>
                    </div>
                    <span class="order-status ${statusClass}">${order.status}</span>
                </div>
                <div class="order-body">
                    <div class="order-details">
                        <p class="ticket-count">${ticketCount} ticket${ticketCount !== 1 ? 's' : ''}</p>
                        <p class="order-total">Total: $${parseFloat(order.total_amount).toFixed(2)}</p>
                    </div>
                    <div class="order-actions">
                        <a href="${CONFIG.ROUTES.ORDER_DETAIL}?id=${order.id}" class="btn btn-secondary">View Details</a>
                        ${order.status === 'PENDING' ? `
                            <button class="btn btn-primary" onclick="App.payOrder('${order.id}')">Pay Now</button>
                            <button class="btn btn-danger" onclick="App.cancelOrder('${order.id}')">Cancel</button>
                        ` : ''}
                    </div>
                </div>
            </div>
        `;
    },

    /**
     * Render pagination for orders
     */
    renderOrdersPagination(container, currentPage, totalPages) {
        let html = '';
        
        if (currentPage > 1) {
            html += `<button class="btn btn-secondary pagination-btn" onclick="App.loadOrders(${currentPage - 1})">← Previous</button>`;
        }
        
        html += `<span class="pagination-info">Page ${currentPage} of ${totalPages}</span>`;
        
        if (currentPage < totalPages) {
            html += `<button class="btn btn-secondary pagination-btn" onclick="App.loadOrders(${currentPage + 1})">Next →</button>`;
        }
        
        container.innerHTML = html;
    },

    /**
     * Cancel an order
     * @param {string} orderId - Order UUID
     */
    async cancelOrder(orderId) {
        if (!confirm('Are you sure you want to cancel this order?')) return;
        
        try {
            await this.apiRequest(`/orders/${orderId}/cancel`, { method: 'POST' });
            this.showMessage('Order cancelled successfully', 'success');
            await this.loadOrders();
        } catch (error) {
            this.showMessage(error.message, 'error');
        }
    },

    /**
     * Pay for an order
     * @param {string} orderId - Order UUID
     */
    async payOrder(orderId) {
        try {
            await this.apiRequest(`/orders/${orderId}/pay`, { method: 'POST' });
            this.showMessage('Payment confirmed successfully!', 'success');
            // Reload based on current page
            if (window.location.pathname.includes('order.html')) {
                await this.loadOrderDetail(orderId);
            } else {
                await this.loadOrders();
            }
        } catch (error) {
            this.showMessage(error.message, 'error');
        }
    },

    /**
     * Load and display order details
     * Requirements: 22.2, 22.3 - Display order details with tickets and event info
     * @param {string} orderId - Order UUID
     */
    async loadOrderDetail(orderId) {
        const container = document.getElementById('order-detail-container');
        if (!container) return;

        try {
            container.innerHTML = `
                <div class="loading-container">
                    <div class="loading"></div>
                    <p>Loading order details...</p>
                </div>
            `;
            
            const order = await this.apiRequest(`/orders/${orderId}`);
            container.innerHTML = this.renderOrderDetail(order);
            
        } catch (error) {
            container.innerHTML = `
                <div class="error-state">
                    <p class="message message-error">${this.escapeHtml(error.message)}</p>
                    <a href="${CONFIG.ROUTES.ORDERS}" class="btn btn-secondary">Back to Orders</a>
                </div>
            `;
        }
    },

    /**
     * Render order detail view
     * Requirements: 22.2, 22.3 - Display order details including tickets and event information
     * @param {Object} order - Order data with items
     * @returns {string} HTML string for order detail
     */
    renderOrderDetail(order) {
        const orderDate = new Date(order.created_at);
        const formattedDate = orderDate.toLocaleDateString('en-US', {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
        
        const statusClass = {
            'PENDING': 'status-pending',
            'PAID': 'status-paid',
            'CANCELLED': 'status-cancelled'
        }[order.status] || '';
        
        const statusText = {
            'PENDING': 'Pending Payment',
            'PAID': 'Paid',
            'CANCELLED': 'Cancelled'
        }[order.status] || order.status;
        
        // Format event date if available
        let eventDateFormatted = '';
        if (order.event_start_time) {
            const eventDate = new Date(order.event_start_time);
            eventDateFormatted = eventDate.toLocaleDateString('en-US', {
                weekday: 'long',
                year: 'numeric',
                month: 'long',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
        }
        
        // Render ticket items
        const ticketItems = order.items && order.items.length > 0 
            ? order.items.map((item, index) => `
                <div class="ticket-item">
                    <div class="ticket-icon">🎫</div>
                    <div class="ticket-info">
                        <span class="ticket-label">Ticket ${index + 1}</span>
                        <span class="ticket-seat">Seat: ${this.escapeHtml(item.seat_number || 'N/A')}</span>
                    </div>
                </div>
            `).join('')
            : '<p class="no-tickets">No tickets in this order</p>';
        
        // Action buttons based on status
        let actionButtons = '';
        if (order.status === 'PENDING') {
            actionButtons = `
                <div class="order-detail-actions">
                    <button class="btn btn-primary" onclick="App.payOrder('${order.id}')">
                        💳 Pay Now
                    </button>
                    <button class="btn btn-danger" onclick="App.cancelOrderFromDetail('${order.id}')">
                        ❌ Cancel Order
                    </button>
                </div>
            `;
        }
        
        return `
            <div class="order-detail">
                <div class="order-detail-header">
                    <a href="${CONFIG.ROUTES.ORDERS}" class="back-link">← Back to Orders</a>
                    <div class="order-title-row">
                        <h1 class="order-detail-title">Order #${order.id.substring(0, 8)}...</h1>
                        <span class="order-status-large ${statusClass}">${statusText}</span>
                    </div>
                </div>
                
                <div id="message-container"></div>
                
                <div class="order-detail-body">
                    <div class="order-detail-section">
                        <h3>📋 Order Information</h3>
                        <div class="order-info-grid">
                            <div class="info-item">
                                <span class="info-label">Order ID</span>
                                <span class="info-value">${order.id}</span>
                            </div>
                            <div class="info-item">
                                <span class="info-label">Order Date</span>
                                <span class="info-value">${formattedDate}</span>
                            </div>
                            <div class="info-item">
                                <span class="info-label">Total Amount</span>
                                <span class="info-value price">${parseFloat(order.total_amount).toFixed(2)}</span>
                            </div>
                            <div class="info-item">
                                <span class="info-label">Status</span>
                                <span class="info-value">
                                    <span class="order-status ${statusClass}">${statusText}</span>
                                </span>
                            </div>
                        </div>
                    </div>
                    
                    ${order.event_title ? `
                        <div class="order-detail-section">
                            <h3>🎭 Event Details</h3>
                            <div class="event-info-card">
                                <h4 class="event-name">${this.escapeHtml(order.event_title)}</h4>
                                ${eventDateFormatted ? `<p class="event-date">📅 ${eventDateFormatted}</p>` : ''}
                            </div>
                        </div>
                    ` : ''}
                    
                    <div class="order-detail-section">
                        <h3>🎫 Tickets (${order.items ? order.items.length : 0})</h3>
                        <div class="tickets-list">
                            ${ticketItems}
                        </div>
                    </div>
                    
                    ${actionButtons}
                </div>
            </div>
        `;
    },

    /**
     * Cancel order from detail page
     * @param {string} orderId - Order UUID
     */
    async cancelOrderFromDetail(orderId) {
        if (!confirm('Are you sure you want to cancel this order? This action cannot be undone.')) return;
        
        try {
            await this.apiRequest(`/orders/${orderId}/cancel`, { method: 'POST' });
            this.showMessage('Order cancelled successfully', 'success');
            // Reload order detail to show updated status
            await this.loadOrderDetail(orderId);
        } catch (error) {
            this.showMessage(error.message, 'error');
        }
    },

    /**
     * Escape HTML to prevent XSS attacks
     * @param {string} text - Text to escape
     * @returns {string} Escaped HTML string
     */
    escapeHtml(text) {
        if (!text) return '';
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
};

// Initialize app when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    App.init();
    
    // Check for registration success message
    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('registered') === 'true') {
        App.showMessage('Registration successful! Please login with your credentials.', 'success');
        // Clean up URL
        window.history.replaceState({}, document.title, window.location.pathname);
    }
});
