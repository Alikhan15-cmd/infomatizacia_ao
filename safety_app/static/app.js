const recordForm = document.querySelector("[data-save-url]");

if (recordForm) {
    const buttons = recordForm.querySelectorAll("button");
    const errorMessage = recordForm.querySelector("[data-form-error]");
    const deleteButton = recordForm.querySelector("[data-delete]");
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

    async function saveRecord(method, values) {
        buttons.forEach((button) => { button.disabled = true; });
        errorMessage.hidden = true;
        try {
            const response = await fetch(recordForm.dataset.saveUrl, {
                method,
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrfToken,
                },
                body: values ? JSON.stringify(values) : undefined,
            });
            if (response.ok) {
                window.location.assign(recordForm.dataset.backUrl);
                return;
            }

            const contentType = response.headers.get("Content-Type") || "";
            const result = contentType.includes("application/json") ? await response.json() : {};
            errorMessage.textContent = result.error || "Операция не выполнена. Повторите попытку.";
        } catch (error) {
            errorMessage.textContent = "Не удалось связаться с сервером. Проверьте соединение.";
        }
        errorMessage.hidden = false;
        buttons.forEach((button) => { button.disabled = false; });
    }

    recordForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(recordForm));
        // Неотмеченный флажок отсутствует в FormData. Сохраняем его как false.
        for (const checkbox of recordForm.querySelectorAll('input[type="checkbox"]')) {
            values[checkbox.name] = checkbox.checked;
        }
        saveRecord(recordForm.dataset.method, values);
    });

    if (deleteButton) {
        deleteButton.addEventListener("click", () => {
            if (window.confirm("Удалить выбранную запись?")) {
                saveRecord("DELETE");
            }
        });
    }
}
