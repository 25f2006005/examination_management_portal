document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".flash-notifications").forEach(function (container) {
        window.setTimeout(function () {
            container.remove();
        }, 4000);
    });
});
