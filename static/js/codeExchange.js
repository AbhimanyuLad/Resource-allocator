
const form = document.getElementById("resourceForm");
const progressBar = document.getElementById("progressBar");
const counter = document.getElementById("counter");


form.addEventListener("submit", async function(e) {
    e.preventDefault();
    const button = document.getElementById("uploadBtn");
    const status = document.getElementById("status");
    const file = document.getElementById("excelFile").files[0];

    if (!file) {
        alert("Please select an Excel file.");
        return;
    }

    button.disabled = true;

    try {
        // STEP 1: CREATE RESOURCE
        status.innerText = "Creating Resource...";

        const response = await fetch("/resources/create/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": document.querySelector(
                    "[name=csrfmiddlewaretoken]"
                ).value
            },
            body: JSON.stringify({
                name: document.getElementById("name").value,
                description: document.getElementById("description").value,
                unit: document.getElementById("unit").value,
                is_active: document.getElementById("is_active").checked
            })
        });
        console.log("Resource creation response:");
        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.error || "Resource creation failed");
        }

        const resourceId = result.resource_id;

        // STEP 2: OPEN WEBSOCKET

        status.innerText = "Resource created. Connecting WebSocket...";
        const protocol = location.protocol === "https:" ? "wss:" : "ws:";
        const socket = new WebSocket(
            `${protocol}//${location.host}/ws/exchange/`
        );

        await new Promise((resolve, reject) => {
            socket.onopen = resolve;
            socket.onerror = () => reject(
                new Error("WebSocket connection failed")
            );
        });

        // STEP 3: READ EXCEL
        status.innerText = "Reading Excel file...";
        const buffer = await file.arrayBuffer();
        const workbook = XLSX.read(buffer, { type: "array" });
        const sheet = workbook.Sheets[workbook.SheetNames[0]];
        const rows = XLSX.utils.sheet_to_json(sheet);

        let processedRows = 0;
        const totalRows = rows.length;

        function updateProgress() {
            const percentage = Math.round((processedRows / totalRows) * 100);

            progressBar.style.width = percentage + "%";
            progressBar.innerText = percentage + "%";
            counter.innerText = `${processedRows} / ${totalRows} rows processed`;
        }

        function resetProgress() {
            processedRows = 0;

            progressBar.style.width = "0%";
            progressBar.innerText = "0%";

            counter.innerText = `0 / ${totalRows} rows processed`;
        }

        socket.onmessage = function(event) {
            const data = JSON.parse(event.data);

            if (data.success) {
                processedRows++;
                updateProgress();
            }
        };

        // STEP 4: SEND ROWS
        status.innerText = "Processing trades...";
        rows.forEach((row, index) => {

            socket.send(JSON.stringify({
                resource_id: resourceId,
                row_number: index + 1,
                customer_code: row["Customer Code"],
                side: row["Side"],
                quantity: row["Quantity"],
                price: row["Price"]
            }));
            
        });

        button.disabled = false;

    } catch (error) {

        status.innerText = error.message;
        button.disabled = false;

    }

});


