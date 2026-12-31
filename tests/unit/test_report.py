from nobody import evidence, report


def test_a_refused_job_with_little_in_it_still_makes_a_page_and_nothing_is_run_from_it():
    told = evidence.build(
        {"job": "job-1", "result": "refused", "why": "<script>x</script>", "stages": [{"stage": "seal", "state": "failed", "seconds": 1.5}]},
        ends_after=60, policy={}, software={}, artifact=None,
    )  # fmt: skip
    page = report.page(told, {"genuine": True, "release": False, "why": ["the job did not end verified"]})
    assert "may not be used" in page and "Verified: this" not in page
    assert "<script" not in page and "&lt;script&gt;" in page
    assert "http" not in page.replace("http-equiv", "")


def test_the_picture_marks_the_right_parts():
    scan = {"map": {"used": "0,3,5", "matches": "0,0,2"}, "pages": 768, "pages_read": 768, "matches": 2}
    drawn = report.picture("Before", scan)
    assert [drawn.count(f'class="{kind}"') for kind in "eumd"] == [1, 1, 1, 1]
    assert "2 to 3 MiB: 5 pages in use, 2 listed values" in drawn
