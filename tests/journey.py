import shutil

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=shutil.which("chromium"))
    page = b.new_page()
    page.set_default_timeout(8000)
    page.goto("http://localhost:5173")
    page.get_by_text("Enter as admin").click()
    page.get_by_text("Development volume · UTC").wait_for()
    page.get_by_text("Errors & timeouts").click()
    page.locator("summary").filter(has_text="order").first.click()
    assert page.get_by_text("tool · Started", exact=False).first.is_visible()
    page.get_by_text("unsupported claim", exact=False).click()
    page.get_by_text("confirm", exact=True).click()
    page.get_by_text("Saved · confirm").wait_for()
    page.get_by_text("Save as a release test").click()
    page.get_by_role("checkbox", name="Save this synthetic case", exact=False).check()
    page.get_by_text("Freeze snapshot").click()
    for variant, result in [("broken", "fail"), ("fixed", "pass")]:
        page.get_by_text(f"Run {variant} candidate").click()
        page.get_by_text(f"Gate · {result}").wait_for()
    print("Verified timeout, review, snapshot, failed regression and passing fix")
    page.get_by_text("Datasets, prompts and release checks").click()
    page.get_by_label("Dataset rows").fill(
        "external_id,input,expected\norder1,hello,defer"
    )
    page.get_by_text("Preview rows").click()
    page.get_by_text("I approve saving these rows").click()
    page.get_by_text("Snapshot saved").wait_for()
    page.get_by_label("baseline SHA").fill("a" * 40)
    page.get_by_label("candidate SHA").fill("b" * 40)
    page.get_by_label("Budget USD", exact=True).fill("1")
    page.get_by_label("Maximum per trial USD").fill("0.1")
    page.get_by_label("Schedule recurring runs").check()
    page.get_by_label("First run UTC").fill("2099-01-01T01:00")
    page.get_by_text("Create schedule", exact=True).click()
    page.get_by_text("Schedule created").wait_for()
    page.get_by_text("Active schedules", exact=True).click()
    page.get_by_text("Stop schedule").click()
    page.get_by_text("No active schedules").wait_for()
    page.get_by_text("Models, tools and incidents", exact=False).click()
    page.get_by_text("Download trace metadata").wait_for()
    page.get_by_text("Rate history and metrics", exact=True).click()
    page.get_by_text("Rebuild minute summaries", exact=True).click()
    page.get_by_text("Minutes queued for rebuild", exact=False).wait_for()
    page.get_by_text("Members and organizations", exact=True).click()
    page.get_by_label("Organization ID", exact=True).wait_for()
    print("Verified dataset publication and administration")
    from uuid import uuid4

    team = "journey-" + uuid4().hex
    page.get_by_text("Create project", exact=True).click()
    page.get_by_label("Project name").fill(team)
    page.get_by_text("Create and switch").click()
    page.get_by_text("No matching requests.").wait_for()
    assert not page.get_by_text("Refund request").count()
    page.get_by_text("Create project", exact=True).click()
    page.get_by_label("Environment ID", exact=True).fill(team + "-stage")
    page.get_by_text("Provision environment").click()
    page.get_by_text("Staging volume · UTC").wait_for()
    page.get_by_label("Environment", exact=True).select_option(team)
    page.get_by_text("Development volume · UTC").wait_for()
    page.get_by_label("Project", exact=True).select_option("demo")
    page.get_by_text("Refund request", exact=True).wait_for()
    page.get_by_text("Filter by interval").click()
    page.locator("details").filter(has_text="Filter by interval").get_by_role(
        "button"
    ).last.click()
    page.get_by_text("Clear interval").click()
    page.get_by_text("Refund request", exact=True).wait_for()
    page.add_script_tag(path="node_modules/axe-core/axe.min.js")
    violations = page.evaluate(
        """async () => (await axe.run(document,{runOnly:{type:"tag", values:["wcag2a","wcag2aa","wcag21a","wcag21aa","wcag22aa"]}})).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"""
    )
    assert not violations, violations
    print("Checked project switching and accessibility")
    b.close()
