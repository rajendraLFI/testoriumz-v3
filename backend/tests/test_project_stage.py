import dataclasses

from testoriumz.platform.project_stage import ProjectProgress, next_module, status_line

DONE = ProjectProgress(
    has_document=True,
    criteria_total=10,
    criteria_settled=10,
    cases_total=12,
    cases_approved=12,
    data_sets_total=12,
    data_sets_approved=12,
    run_active=False,
    has_run=True,
    last_run_blocked=0,
)


def with_(**changes: object) -> ProjectProgress:
    return dataclasses.replace(DONE, **changes)  # type: ignore[arg-type]


def test_next_module() -> None:
    assert next_module(DONE) == "analyse"
    assert next_module(with_(has_document=False)) == "requirements"
    assert next_module(with_(criteria_settled=7)) == "requirements"
    assert next_module(with_(cases_total=0)) == "test_plan"
    assert next_module(with_(data_sets_approved=11)) == "test_plan"
    assert next_module(with_(has_run=False)) == "test_lab"
    # a live run or a blocked last run needs attention first, whatever else is open
    assert next_module(with_(run_active=True, criteria_settled=7)) == "test_lab"
    assert next_module(with_(last_run_blocked=3, cases_approved=1)) == "test_lab"


def test_a_new_project_starts_with_requirements() -> None:
    """Until V9 the counts do not exist yet and are passed as zero (stage sheet V1)."""
    empty = ProjectProgress(
        has_document=False,
        criteria_total=0,
        criteria_settled=0,
        cases_total=0,
        cases_approved=0,
        data_sets_total=0,
        data_sets_approved=0,
        run_active=False,
        has_run=False,
        last_run_blocked=0,
    )
    assert next_module(empty) == "requirements"
    # a document without any criteria yet is still in Requirements
    assert next_module(dataclasses.replace(empty, has_document=True)) == "requirements"


def test_status_line_says_what_holds_the_project_in_its_module() -> None:
    """The one line on each project card (plan section 7.1). It follows the same order as
    `next_module`, so the line always explains the column the card sits in."""
    assert status_line(DONE) == "All cases have run"
    assert status_line(with_(has_run=False)) == "Ready to run"
    assert status_line(with_(run_active=True, criteria_settled=7)) == "A run is in progress"
    assert status_line(with_(last_run_blocked=3)) == "3 cases could not run in the last run"
    assert status_line(with_(last_run_blocked=1)) == "1 case could not run in the last run"
    assert status_line(with_(has_document=False)) == "No document yet"
    assert status_line(with_(criteria_total=0, criteria_settled=0)) == "No criteria yet"
    assert status_line(with_(criteria_settled=7)) == "7 of 10 criteria reviewed"
    assert status_line(with_(cases_total=0, cases_approved=0)) == "No test cases yet"
    assert status_line(with_(cases_approved=9)) == "9 of 12 cases approved"
    assert status_line(with_(data_sets_approved=11)) == "11 of 12 data sets approved"
    # one of one reads as singular
    one = with_(cases_total=1, cases_approved=0, data_sets_total=1, data_sets_approved=1)
    assert status_line(one) == "0 of 1 case approved"


def test_status_line_and_next_module_agree_for_a_new_project() -> None:
    empty = ProjectProgress(
        has_document=False,
        criteria_total=0,
        criteria_settled=0,
        cases_total=0,
        cases_approved=0,
        data_sets_total=0,
        data_sets_approved=0,
        run_active=False,
        has_run=False,
        last_run_blocked=0,
    )
    assert (next_module(empty), status_line(empty)) == ("requirements", "No document yet")
