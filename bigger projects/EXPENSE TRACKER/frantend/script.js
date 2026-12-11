const API_URL =
    window.location.hostname === "localhost" ||
        window.location.hostname === "127.0.0.1"
        ? "http://127.0.0.1:5000"
        : "https://python-programming-1-8ew8.onrender.com";

document.body.style.display = "none";

function showNotification(status, message) {
    window.location.href =
        `notification.html?type=result&status=${encodeURIComponent(status)}&message=${encodeURIComponent(message)}`;
}

let transactions = [];

let monthlyBudget = 0;

let totalIncome = 0;

let totalExpenses = 0

const balanceElement = document.getElementById("balance");
const incomeElement = document.getElementById("income");
const expensesElement = document.getElementById("expenses");
const filterCategory = document.getElementById("filter-category");
const searchInput = document.getElementById("search-transaction");

const expenseForm = document.getElementById("expense-form");
const incomeForm = document.getElementById("income-form");
const incomeAmountInput = document.getElementById("income-amount");
const incomeCategoryInput = document.getElementById("income-category");
const amountInput = document.getElementById("amount");
const categoryInput = document.getElementById("category");

const transactionList = document.getElementById("transaction-list");
const budgetInput = document.getElementById("budget-limit");
const setBudgetButton = document.getElementById("set-budget");
const loadingMessage = document.getElementById("loadingMessage");
const monthlyLimitElement = document.getElementById("monthly-limit");
const monthlySpentElement = document.getElementById("monthly-spent");
const remainingBudgetElement = document.getElementById("remaining-budget");
const budgetMessage = document.getElementById("budget-message");
const exportCsvLink = document.getElementById("export-csv");

async function fetchTransactions() {
    try {
        const response = await fetch(`${API_URL}/transactions`, {
            credentials: "include"
        });

        const result = await response.json().catch(() => ({}));

        if (response.status === 401) {
            window.location.href = "login.html";
            throw new Error("Session expired. Please login again.");
        }

        if (!response.ok) {
            throw new Error(
                result.error || "Failed to fetch transactions."
            );
        }

        if (!Array.isArray(result)) {
            throw new Error("Invalid transaction data received.");
        }

        console.log("Transactions:", result);

        return result;

    } catch (error) {
        console.error("Error fetching transactions:", error);
        throw error;
    }
}



async function loadTransactions() {
    loadingMessage.textContent = "Loading transactions...";

    try {
        const databaseTransactions = await fetchTransactions();

        transactions = databaseTransactions;

        const activitySections = document.getElementById("activity-sections");

        if (activitySections) {
            activitySections.style.display =
                transactions.length > 0 ? "block" : "none";
        }

        totalIncome = transactions
            .filter(item => item.type === "income")
            .reduce((total, item) => total + Number(item.amount), 0);

        totalExpenses = transactions
            .filter(item => item.type === "expense")
            .reduce((total, item) => total + Number(item.amount), 0);

        renderTransactions();

        updateDashboard();
        updateChart();
        updateIncomeChart();
        updateBudget();

        loadingMessage.textContent = "";

    } catch (error) {
        console.error("Error loading transactions:", error);

        loadingMessage.textContent =
            "Unable to load transactions. Please check your backend connection and refresh.";
    }
}


async function loadUserBudget() {
    try {
        const response = await fetch(`${API_URL}/budget`, {
            method: "GET",
            credentials: "include"
        });

        if (!response.ok) {
            console.error("Unable to load budget");
            return;
        }

        const data = await response.json();

        if (data.monthly_budget !== null) {
            monthlyBudget = Number(data.monthly_budget);

            budgetInput.value = "";
            budgetInput.disabled = true;
            setBudgetButton.disabled = true;
        } else {
            monthlyBudget = 0;

            budgetInput.disabled = false;
            setBudgetButton.disabled = false;
        }

        updateBudget();

    } catch (error) {
        console.error("Budget loading error:", error);
    }
}


//                 Updates the dashboard income, expenses, and available balance.

function updateDashboard() {
    incomeElement.textContent = `₹${totalIncome.toFixed(2)}`;
    expensesElement.textContent = `₹${totalExpenses.toFixed(2)}`;

    const balance = totalIncome - totalExpenses;
    balanceElement.textContent = `₹${balance.toFixed(2)}`;
}

//                Handles adding new expenses and deleting existing expenses.


expenseForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const amount = Number(amountInput.value);
    const category = categoryInput.value;

    if (!Number.isFinite(amount) || amount <= 0) {
        showNotification("error", "Please enter a valid amount.");
        return;
    }

    const monthlyExpenses = getMonthlyExpenses();

    if (monthlyBudget > 0 && monthlyExpenses + amount > monthlyBudget) {
        showNotification(
            "warning",
            "Monthly budget limit exceeded! Increase your budget to add this expense."
        );
        return;
    }

    try {
        const response = await fetch(`${API_URL}/transactions`, {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                amount: amount,
                category: category,
                type: "expense"
            })
        });

        const result = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(result.error || "Failed to save expense.");
        }

        await loadTransactions();

        expenseForm.reset();

        showNotification("success", "Expense added successfully!");

    } catch (error) {
        console.error("Error saving expense:", error);

        showNotification(
            "error",
            error.message || "Network error. Please try again."
        );
    }
});



//                          Displays saved transactions and allows users to delete them.

function renderTransactions() {
    transactionList.innerHTML = "";

    transactions.forEach(function (item) {
        const editButton = document.createElement("button");
        editButton.textContent = "Update ";
        editButton.className = "edit-button";

        editButton.addEventListener("click", function () {
            window.location.href =
                `edit-transactions.html?id=${item.id}`;
        });

        const transaction = document.createElement("div");
        transaction.className = "transaction-item";

        const details = document.createElement("span");
        details.textContent =
            `${item.category}: ₹${item.amount.toFixed(2)} (${item.type === "income" ? "Income" : "Expense"}) | ${item.date || "Old transaction"}`;

        const deleteButton = document.createElement("button");
        deleteButton.textContent = "Delete";
        deleteButton.className = "delete-button";

        // Deletes a saved transaction and refreshes all related data.

        deleteButton.addEventListener("click", function () {
            window.location.href =
                `notification.html?type=confirm&action=delete&id=${item.id}`;
        });

        transaction.appendChild(details);
        transaction.appendChild(editButton);
        transaction.appendChild(deleteButton);
        transactionList.appendChild(transaction);
    });
}

//                    Handles adding new income and deleting existing income.
incomeForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const amount = Number(incomeAmountInput.value);
    const category = incomeCategoryInput.value.trim();

    if (!Number.isFinite(amount) || amount <= 0) {
        showNotification("error", "Please enter a valid income amount.");
        return;
    }

    if (category === "") {
        showNotification("error", "Please enter a valid category.");
        return;
    }

    try {
        const response = await fetch(`${API_URL}/transactions`, {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                amount: amount,
                category: category,
                type: "income"
            })
        });

        const result = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(result.error || "Failed to save income.");
        }
        await loadTransactions();

        incomeForm.reset();

        showNotification("success", "Income added successfully!");

    } catch (error) {
        console.error("Income save error:", error);

        showNotification(
            "error",
            error.message || "Network error. Please try again."
        );
    }
});

//                      Filters transactions by search text and selected category.

function filterTransactions() {
    const searchText = searchInput.value.toLowerCase().trim();
    const selectedCategory = filterCategory.value;
    const allTransactions = document.querySelectorAll(".transaction-item");

    allTransactions.forEach(function (transaction) {
        const details = transaction.querySelector("span").textContent.toLowerCase();

        const matchesSearch = details.includes(searchText);
        const matchesCategory =
            selectedCategory === "All" ||
            details.startsWith(selectedCategory.toLowerCase() + ":");

        transaction.style.display =
            matchesSearch && matchesCategory ? "flex" : "none";
    });
}

//                       Runs the filter whenever the user searches or changes category.

searchInput.addEventListener("input", filterTransactions);
filterCategory.addEventListener("change", filterTransactions);

//  Stores the expense chart instance.
let expenseChart;

//                      Creates or updates the expense chart by category.

function updateChart() {
    const chartCanvas = document.getElementById("expense-chart");

    if (!chartCanvas || typeof Chart === "undefined") {
        return;
    }

    const categories = ["Food", "Travel", "Shopping", "Bills", "Other"];

    const categoryTotals = categories.map(function (category) {
        return transactions
            .filter(function (item) {
                return item.type === "expense" &&
                    item.category === category;
            })
            .reduce(function (total, item) {
                return total + Number(item.amount);
            }, 0);
    });

    if (expenseChart) {
        expenseChart.data.datasets[0].data = categoryTotals;
        expenseChart.update();
        return;
    }

    expenseChart = new Chart(chartCanvas, {
        type: "bar",
        data: {
            labels: categories,
            datasets: [{
                label: "Expenses by Category (₹)",
                data: categoryTotals,
                backgroundColor: [
                    "#fb923c",
                    "#f97316",
                    "#fdba74",
                    "#ea580c",
                    "#fb923c"
                ],
                borderWidth: 1
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

// Stores the income chart instance.
let incomeChart;

//                    Creates or updates the income chart by category.

function updateIncomeChart() {
    const chartCanvas = document.getElementById("income-chart");

    if (!chartCanvas || typeof Chart === "undefined") {
        return;
    }

    const categories = [
        "Salary",
        "Pocket Money",
        "Gift",
        "Other Income"
    ];

    const categoryTotals = categories.map(function (category) {
        return transactions
            .filter(function (item) {
                return item.type === "income" &&
                    item.category === category;
            })
            .reduce(function (total, item) {
                return total + Number(item.amount);
            }, 0);
    });

    if (incomeChart) {
        incomeChart.data.datasets[0].data = categoryTotals;
        incomeChart.update();
        return;
    }

    incomeChart = new Chart(chartCanvas, {
        type: "bar",
        data: {
            labels: categories,
            datasets: [{
                label: "Income by Category (₹)",
                data: categoryTotals,
                backgroundColor: [
                    "#60a5fa",
                    "#3b82f6",
                    "#93c5fd",
                    "#2563eb"
                ],
                borderWidth: 1
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

//                 Saves the monthly budget entered by the user.


setBudgetButton.addEventListener("click", async function () {
    const budget = Number(budgetInput.value);

    if (!Number.isFinite(budget) || budget <= 0) {
        showNotification("error", "Please enter a valid budget amount.");
        return;
    }

    try {
        const response = await fetch(`${API_URL}/budget`, {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                monthly_budget: budget
            })
        });

        const data = await response.json();

        if (!response.ok) {
            showNotification("error", data.error || "Unable to save budget.");
            return;
        }

        monthlyBudget = Number(data.monthly_budget);

        budgetInput.disabled = true;
        setBudgetButton.disabled = true;

        updateBudget();
        budgetInput.value = "";

        showNotification("success", "Monthly budget saved successfully!");

    } catch (error) {
        console.error("Budget save error:", error);
        showNotification("error", error.message);
    }
});

// Calculates monthly expenses and updates the budget details.
function updateBudget() {
    const monthlyExpenses = getMonthlyExpenses();
    if (!monthlyBudget || monthlyBudget <= 0) {
        budgetMessage.textContent = "";
        monthlyLimitElement.textContent = "Not set";
        monthlySpentElement.textContent = `₹${monthlyExpenses.toFixed(2)}`;
        remainingBudgetElement.textContent = "—";
        return;
    }

    const remaining = monthlyBudget - monthlyExpenses;

    monthlyLimitElement.textContent = `₹${monthlyBudget.toFixed(2)}`;
    monthlySpentElement.textContent = `₹${monthlyExpenses.toFixed(2)}`;
    remainingBudgetElement.textContent = `₹${remaining.toFixed(2)}`;

    // Displays a message based on the remaining budget.
    if (remaining < 0) {
        budgetMessage.textContent = "⚠️ Monthly budget exceeded!";
        budgetMessage.style.color = "red";
    } else {
        budgetMessage.textContent = "Budget is within limit.";
        budgetMessage.style.color = "green";
    }
}

//         Calculates the total expenses for the current month.

function getMonthlyExpenses() {
    const currentMonth = new Date().getMonth();
    const currentYear = new Date().getFullYear();

    return transactions
        .filter(function (item) {
            if (!item.date || item.type !== "expense") {
                return false;
            }

            const transactionDate = new Date(item.date);

            return !isNaN(transactionDate.getTime()) &&
                transactionDate.getMonth() === currentMonth &&
                transactionDate.getFullYear() === currentYear;
        })
        .reduce(function (total, item) {
            return total + Number(item.amount);
        }, 0);
}


const logoutButton = document.getElementById("logout-btn");

if (logoutButton) {
    logoutButton.addEventListener("click", async function () {
        try {
            const response = await fetch(`${API_URL}/auth/logout`, {
                method: "POST",
                credentials: "include"
            });

            if (!response.ok) {
                throw new Error("Logout failed");
            }

            window.location.href = "login.html";

        } catch (error) {
            alert("Could not logout. Please try again.");
            console.error("Logout error:", error);
        }
    });
}

async function checkLogin() {

    if (sessionStorage.getItem("expense_tracker_tab") !== "active") {
        window.location.replace("login.html");
        return;
    }

    try {
        const response = await fetch(`${API_URL}/auth/me`, {
            credentials: "include"
        });

        if (!response.ok) {
            sessionStorage.removeItem("expense_tracker_tab");
            window.location.replace("login.html");
            return;
        }

        document.body.style.display = "block";

    } catch (error) {
        window.location.replace("login.html");
    }
}

exportCsvLink.addEventListener("click", function (event) {
    event.preventDefault();

    if (!transactions || transactions.length === 0) {
        showNotification("warning", "No transactions available to export.");
        return;
    }

    const headers = [
        "ID",
        "Date",
        "Type",
        "Category",
        "Description",
        "Amount"
    ];

    function escapeCsv(value) {
        let text = String(value ?? "");

        // Prevent spreadsheet formula injection
        if (/^[=+\-@\t\r]/.test(text)) {
            text = "'" + text;
        }

        return `"${text.replace(/"/g, '""')}"`;
    }

    const rows = transactions.map(transaction => [
        transaction.id,
        transaction.date,
        transaction.type,
        transaction.category,
        transaction.description,
        transaction.amount
    ]);

    const csvContent = [
        headers.map(escapeCsv).join(","),
        ...rows.map(row => row.map(escapeCsv).join(","))
    ].join("\r\n");

    const blob = new Blob(
        ["\uFEFF" + csvContent],
        { type: "text/csv;charset=utf-8;" }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "expense-tracker-transactions.csv";

    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(url);

    showNotification("success", "CSV exported successfully!");
});

loadTransactions();
loadUserBudget();

checkLogin();
