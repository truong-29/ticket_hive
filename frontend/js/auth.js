/**
 * TicketHive - Authentication Module
 * Handles user authentication, token management, and session control
 * Requirements: 14.1, 14.2, 14.3, 14.4, 14.5
 */

const Auth = {
    /**
     * Get stored access token from LocalStorage
     * @returns {string|null} The access token or null if not found
     */
    getAccessToken() {
        return localStorage.getItem(CONFIG.ACCESS_TOKEN_KEY);
    },

    /**
     * Get stored refresh token from LocalStorage
     * @returns {string|null} The refresh token or null if not found
     */
    getRefreshToken() {
        return localStorage.getItem(CONFIG.REFRESH_TOKEN_KEY);
    },

    /**
     * Store tokens in LocalStorage on successful login
     * Requirements: 14.2 - Store tokens in LocalStorage on success
     * @param {string} accessToken - The JWT access token
     * @param {string} refreshToken - The JWT refresh token
     */
    setTokens(accessToken, refreshToken) {
        if (accessToken) {
            localStorage.setItem(CONFIG.ACCESS_TOKEN_KEY, accessToken);
        }
        if (refreshToken) {
            localStorage.setItem(CONFIG.REFRESH_TOKEN_KEY, refreshToken);
        }
    },

    /**
     * Clear all tokens from LocalStorage
     * Requirements: 14.3 - Clear tokens from LocalStorage on logout
     */
    clearTokens() {
        localStorage.removeItem(CONFIG.ACCESS_TOKEN_KEY);
        localStorage.removeItem(CONFIG.REFRESH_TOKEN_KEY);
    },

    /**
     * Check if user is currently authenticated
     * @returns {boolean} True if user has a valid access token
     */
    isAuthenticated() {
        const token = this.getAccessToken();
        return !!token && token.length > 0;
    },

    /**
     * Register new user account
     * Requirements: 14.4, 14.5 - Registration form and redirect on success
     * @param {string} email - User email address
     * @param {string} password - User password (min 8 characters)
     * @returns {Promise<Object>} User data on success
     * @throws {Error} Registration error with message
     */
    async register(email, password) {
        const response = await fetch(`${CONFIG.API_BASE_URL}/auth/register`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ email, password })
        });

        const data = await response.json();

        if (!response.ok) {
            // Handle validation errors
            if (response.status === 422 && data.detail) {
                const errorMessages = Array.isArray(data.detail) 
                    ? data.detail.map(err => err.msg).join(', ')
                    : data.detail;
                throw new Error(errorMessages);
            }
            throw new Error(data.message || data.detail || 'Registration failed');
        }

        return data;
    },

    /**
     * Login user with email and password
     * Requirements: 14.1, 14.2 - Login form and token storage
     * @param {string} email - User email address
     * @param {string} password - User password
     * @returns {Promise<Object>} Token pair on success
     * @throws {Error} Login error with message
     */
    async login(email, password) {
        const response = await fetch(`${CONFIG.API_BASE_URL}/auth/login`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ email, password })
        });

        const data = await response.json();

        if (!response.ok) {
            // Handle specific error cases
            if (response.status === 401) {
                throw new Error('Invalid email or password');
            }
            if (response.status === 429) {
                throw new Error('Too many login attempts. Please try again later.');
            }
            throw new Error(data.message || data.detail || 'Login failed');
        }

        // Store tokens in LocalStorage on success (Requirement 14.2)
        this.setTokens(data.access_token, data.refresh_token);
        return data;
    },

    /**
     * Refresh access token using refresh token
     * @returns {Promise<Object>} New token pair on success
     * @throws {Error} Refresh error
     */
    async refreshAccessToken() {
        const refreshToken = this.getRefreshToken();
        if (!refreshToken) {
            throw new Error('No refresh token available');
        }

        const response = await fetch(`${CONFIG.API_BASE_URL}/auth/refresh`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ refresh_token: refreshToken })
        });

        if (!response.ok) {
            // Clear tokens and require re-login
            this.clearTokens();
            throw new Error('Session expired. Please login again.');
        }

        const data = await response.json();
        this.setTokens(data.access_token, data.refresh_token);
        return data;
    },

    /**
     * Logout user - clear tokens and redirect to login
     * Requirements: 14.3 - Clear tokens and redirect to login page
     */
    logout() {
        // Clear all tokens from LocalStorage
        this.clearTokens();
        // Redirect to login page
        window.location.href = CONFIG.ROUTES.LOGIN;
    },

    /**
     * Get authorization header for API requests
     * @returns {Object} Headers object with Authorization if authenticated
     */
    getAuthHeader() {
        const token = this.getAccessToken();
        return token ? { 'Authorization': `Bearer ${token}` } : {};
    },

    /**
     * Require authentication - redirect to login if not authenticated
     * @returns {boolean} True if authenticated, false otherwise
     */
    requireAuth() {
        if (!this.isAuthenticated()) {
            window.location.href = CONFIG.ROUTES.LOGIN;
            return false;
        }
        return true;
    },

    /**
     * Parse JWT token to get payload (without verification)
     * @param {string} token - JWT token string
     * @returns {Object|null} Decoded payload or null if invalid
     */
    parseToken(token) {
        try {
            const base64Url = token.split('.')[1];
            const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
            const jsonPayload = decodeURIComponent(
                atob(base64)
                    .split('')
                    .map(c => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
                    .join('')
            );
            return JSON.parse(jsonPayload);
        } catch (e) {
            return null;
        }
    },

    /**
     * Get current user info from token
     * @returns {Object|null} User info or null if not authenticated
     */
    getCurrentUser() {
        const token = this.getAccessToken();
        if (!token) return null;
        return this.parseToken(token);
    }
};
