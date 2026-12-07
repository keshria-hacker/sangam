# 🧪 Testing/Evaluation: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of testing frameworks, evaluation methodologies, quality assurance patterns, benchmark systems, and testing tools from multiple open-source projects.

> **Source Projects**: Keploy, awesome-llm-apps (evaluations), Agency Agents (testing division), OpenMAIC (evals), hindsight, graphify, mempalace

---

## 📚 Table of Contents

1. [Testing Agency Capabilities](#testing-agency-capabilities)
2. [API Testing](#api-testing)
3. [Evaluation Methodologies](#evaluation-methodologies)
4. [Quality Assurance Patterns](#quality-assurance-patterns)
5. [Performance Testing](#performance-testing)
6. [Security Testing](#security-testing)
7. [Accessibility Testing](#accessibility-testing)
8. [Benchmark Systems](#benchmark-systems)
9. [Code Examples](#code-examples)

---

## Testing Agency Capabilities

### From Agency Agents - Testing Division (9 agents)

| Agent | Specialty | Use Case |
|-------|-----------|----------|
| Evidence Collector | Screenshot-based QA, visual proof | UI testing, visual verification, bug documentation |
| Reality Checker | Evidence-based certification, quality gates | Production readiness, quality approval, release certification |
| Test Results Analyzer | Test evaluation, metrics analysis | Test output analysis, quality insights, coverage reporting |
| Performance Benchmarker | Performance testing, optimization | Speed testing, load testing, performance tuning |
| API Tester | API validation, integration testing | API testing, endpoint verification, integration QA |
| Tool Evaluator | Technology assessment, tool selection | Evaluating tools, software recommendations, tech decisions |
| Workflow Optimizer | Process analysis, workflow improvement | Process optimization, efficiency gains, automation opportunities |
| Accessibility Auditor | WCAG auditing, assistive technology testing | Accessibility compliance, screen reader testing, inclusive design verification |
| Test Automation Engineer | Playwright/Cypress E2E, flake elimination, CI parallelization | Browser test suites, deterministic pipelines, trace-driven failure debugging |

### Testing Philosophy

**From Reality Checker agent:**
- Evidence-based certification
- Quality gates before release
- Objective criteria
- Traceable decisions

**From Test Automation Engineer:**
- Deterministic pipelines
- Flake elimination
- CI parallelization
- Trace-driven debugging

---

## API Testing

### From Keploy

**Capabilities:**
- API test case generation
- Request/response validation
- Mocking and stubbing
- Integration testing
- Test coverage analysis

**Testing Patterns:**
```go
// Keploy-style test definition
type TestCase struct {
    Name     string
    Request  Request
    Response Response
    Assertions []Assertion
}

type Request struct {
    Method     string
    URL        string
    Headers    map[string]string
    Body       []byte
}

type Response struct {
    Status     int
    Headers    map[string]string
    Body       []byte
    Latency    time.Duration
}

type Assertion struct {
    Type     string // "status_code", "body_contains", "json_path", etc.
    Expected interface{}
}
```

**Test execution:**
```go
// Run tests
func RunTests(tests []TestCase) TestResults {
    results := TestResults{}

    for _, tc := range tests {
        result := TestCaseResult{
            Name: tc.Name,
            Status: "passed",
        }

        // Make request
        req, _ := http.NewRequest(tc.Request.Method, tc.Request.URL, bytes.NewReader(tc.Request.Body))
        for k, v := range tc.Request.Headers {
            req.Header.Set(k, v)
        }

        start := time.Now()
        resp, err := http.DefaultClient.Do(req)
        result.Latency = time.Since(start)

        if err != nil {
            result.Status = "failed"
            result.Error = err.Error()
            results.Failed = append(results.Failed, result)
            continue
        }
        defer resp.Body.Close()

        body, _ := io.ReadAll(resp.Body)

        // Check status code
        if resp.StatusCode != tc.Response.Status {
            result.Status = "failed"
            result.Error = fmt.Sprintf("Expected status %d, got %d", tc.Response.Status, resp.StatusCode)
            results.Failed = append(results.Failed, result)
            continue
        }

        // Check body
        if string(body) != string(tc.Response.Body) {
            result.Status = "failed"
            result.Error = "Response body mismatch"
            results.Failed = append(results.Failed, result)
            continue
        }

        // Run custom assertions
        for _, assertion := range tc.Assertions {
            if !assert(assertion, resp, body) {
                result.Status = "failed"
                result.Error = fmt.Sprintf("Assertion failed: %s", assertion.Type)
                results.Failed = append(results.Failed, result)
                break
            }
        }

        if result.Status == "passed" {
            results.Passed = append(results.Passed, result)
        }
    }

    return results
}
```

### API Testing from Testing Division

**API Tester agent capabilities:**
- Endpoint verification
- Integration testing
- Contract testing
- Response validation
- Error handling verification

---

## Evaluation Methodologies

### From awesome-llm-apps (Self-Improving Agent Skills)

**Evaluation-driven development:**
```python
# Skill evaluation pattern
class SkillEvaluator:
    def __init__(self, eval_suite: list[EvaluationCase]):
        self.eval_suite = eval_suite

    def evaluate(self, skill: AgentSkill) -> EvaluationResult:
        results = []

        for case in self.eval_suite:
            # Run skill on test case
            output = skill.execute(case.input)

            # Evaluate output
            score = self.score_output(output, case.expected)
            passed = score >= case.passing_threshold

            results.append(EvaluationCaseResult(
                case_id=case.id,
                input=case.input,
                output=output,
                expected=case.expected,
                score=score,
                passed=passed,
            ))

        return EvaluationResult(
            skill_name=skill.name,
            total_cases=len(self.eval_suite),
            passed=sum(1 for r in results if r.passed),
            failed=sum(1 for r in results if not r.passed),
            average_score=sum(r.score for r in results) / len(results),
            case_results=results,
        )

    def score_output(self, output: Any, expected: Any) -> float:
        # Various scoring strategies
        if isinstance(expected, str):
            return self.text_similarity_score(output, expected)
        elif isinstance(expected, bool):
            return 1.0 if output == expected else 0.0
        elif isinstance(expected, dict):
            return self.structured_match_score(output, expected)
        # ... more strategies
```

**Self-improving skills:**
- Skills that rewrite themselves
- Evaluation-driven optimization
- Gemini and ADK for improvement

### From Mem0 (Memory Benchmarks)

**Benchmark datasets:**
- **LoCoMo**: Long-context memory evaluation
- **LongMemEval**: Long-term memory evaluation
- **BEAM**: Production-scale memory (1M, 10M token contexts)

**Evaluation metrics:**
- Recall accuracy
- Token efficiency
- Latency (p50, p95, p99)
- Context utilization

**Benchmark results tracking:**
```python
# Benchmark tracking
class BenchmarkTracker:
    def __init__(self, benchmark_name: str):
        self.benchmark_name = benchmark_name
        self.results = []

    def run_case(self, case: BenchmarkCase, model: Model) -> BenchmarkResult:
        start = time.time()

        # Run evaluation
        output = model.generate(case.input)

        # Evaluate
        metrics = evaluate_output(output, case.expected)

        latency = time.time() - start

        result = BenchmarkResult(
            case_id=case.id,
            model=model.name,
            output=output,
            metrics=metrics,
            latency=latency,
            tokens_used=count_tokens(case.input) + count_tokens(output),
        )

        self.results.append(result)

        return result

    def summarize(self) -> BenchmarkSummary:
        return BenchmarkSummary(
            benchmark_name=self.benchmark_name,
            total_cases=len(self.results),
            average_score=sum(r.metrics.score for r in self.results) / len(self.results),
            average_latency=statistics.mean(r.latency for r in self.results),
            average_tokens=statistics.mean(r.tokens_used for r in self.results),
            results=self.results,
        )
```

### From OpenMAIC (Evals)

**Evaluation areas:**
- Generation quality
- Scene accuracy
- TTS quality
- Interactive functionality
- Export correctness

---

## Quality Assurance Patterns

### Evidence-Based QA (from Evidence Collector)

**Screenshot-based verification:**
```python
# Visual regression testing
class VisualTester:
    def __init__(self, base_url: str, screenshot_dir: str):
        self.base_url = base_url
        self.screenshot_dir = screenshot_dir
        self.browser =webkit_browser

    async def capture_screenshot(self, url: str, name: str) -> str:
        """Capture screenshot for visual comparison"""
        await self.browser.goto(url)
        await self.browser.wait_for_load_state("networkidle")

        filepath = os.path.join(self.screenshot_dir, f"{name}.png")
        await self.browser.screenshot(path=filepath)

        return filepath

    async def compare_screenshots(self,
                                   current_path: str,
                                   baseline_path: str,
                                   threshold: float = 0.95) -> VisualComparison:
        """Compare screenshots with threshold"""
        current = Image.open(current_path)
        baseline = Image.open(baseline_path)

        # Resize if needed
        if current.size != baseline.size:
            baseline = baseline.resize(current.size)

        # Compare
        diff = ImageChops.difference(current, baseline)
        diff_pixels = list(diff.getdata())

        total_pixels = len(diff_pixels)
        different_pixels = sum(1 for p in diff_pixels if p != (0, 0, 0, 255))

        similarity = 1 - (different_pixels / total_pixels)

        return VisualComparison(
            current_path=current_path,
            baseline_path=baseline_path,
            similarity=similarity,
            passed=similarity >= threshold,
            different_pixels=different_pixels,
        )
```

### Quality Gates (from Reality Checker)

**Production readiness gates:**
```python
class QualityGate:
    def __init__(self, criteria: list[QualityCriteria]):
        self.criteria = criteria

    def evaluate(self, evidence: list[Evidence]) -> QualityAssessment:
        results = []

        for criterion in self.criteria:
            evidence_for_criterion = [
                e for e in evidence if e.type == criterion.evidence_type
            ]

            if not evidence_for_criterion:
                results.append(QualityCriterionResult(
                    criterion=criterion,
                    status="missing_evidence",
                    message=f"No {criterion.evidence_type} evidence provided",
                ))
                continue

            passed = criterion.check(evidence_for_criterion)

            results.append(QualityCriterionResult(
                criterion=criterion,
                status="passed" if passed else "failed",
                evidence=evidence_for_criterion,
            ))

        all_passed = all(r.status == "passed" for r in results)

        return QualityAssessment(
            overall_passed=all_passed,
            criteria_results=results,
            recommended_actions=self.get_recommendations(results),
        )

    def get_recommendations(self, results: list[QualityCriterionResult]) -> list[str]:
        recommendations = []

        for r in results:
            if r.status == "missing_evidence":
                recommendations.append(f"Provide {r.criterion.evidence_type} evidence for: {r.criterion.name}")
            elif r.status == "failed":
                recommendations.append(f"Fix: {r.criterion.name} - {r.message}")

        return recommendations

# Example criteria
criteria = [
    QualityCriteria(
        name="Test Coverage",
        evidence_type="coverage_report",
        check=lambda evidence: evidence[0].coverage >= 80,
    ),
    QualityCriteria(
        name="No Critical Bugs",
        evidence_type="bug_report",
        check=lambda evidence: all(b.severity != "critical" for b in evidence[0].bugs),
    ),
    QualityCriteria(
        name="Performance Baseline",
        evidence_type="performance_benchmark",
        check=lambda evidence: evidence[0].p95_latency < 1000,  # 1 second
    ),
    QualityCriteria(
        name="Security Scan",
        evidence_type="security_scan",
        check=lambda evidence: evidence[0].vulnerabilities == 0,
    ),
]
```

---

## Performance Testing

### From Performance Benchmarker

**Performance testing patterns:**
```python
class PerformanceBenchmark:
    def __init__(self,
                 workload: Callable,
                 iterations: int = 100,
                 warmup: int = 10):
        self.workload = workload
        self.iterations = iterations
        self.warmup = warmup

    def run(self) -> PerformanceMetrics:
        # Warmup
        for _ in range(self.warmup):
            self.workload()

        # Measure
        latencies = []
        cpu_usage = []
        memory_usage = []

        for _ in range(self.iterations):
            start = time.perf_counter()

            result = self.workload()

            end = time.perf_counter()
            latencies.append((end - start) * 1000)  # ms

            # Get resource usage
            cpu_usage.append(get_cpu_usage())
            memory_usage.append(get_memory_usage())

        # Calculate statistics
        latencies_sorted = sorted(latencies)

        return PerformanceMetrics(
            iterations=self.iterations,
            min_latency=min(latencies),
            max_latency=max(latencies),
            mean_latency=statistics.mean(latencies),
            median_latency=statistics.median(latencies),
            p50_latency=latencies_sorted[int(len(latencies) * 0.5)],
            p95_latency=latencies_sorted[int(len(latencies) * 0.95)],
            p99_latency=latencies_sorted[int(len(latencies) * 0.99)],
            std_dev=statistics.stdev(latencies) if len(latencies) > 1 else 0,
            cpu_percent_mean=statistics.mean(cpu_usage),
            memory_mb_mean=statistics.mean(memory_usage),
            result=result,
        )

    def compare(self, baseline: PerformanceMetrics, current: PerformanceMetrics) -> PerformanceComparison:
        """Compare current performance to baseline"""
        latency_change = ((current.mean_latency - baseline.mean_latency) / baseline.mean_latency) * 100

        return PerformanceComparison(
            baseline=baseline,
            current=current,
            latency_change_percent=latency_change,
            regression_detected=latency_change > 10,  # 10% regression threshold
            recommendations=self.get_recommendations(baseline, current),
        )
```

### Load Testing

```python
class LoadTester:
    def __init__(self,
                 endpoint: str,
                 request_generator: Callable[[int], Request],
                 concurrency_levels: list[int] = [1, 5, 10, 50, 100]):
        self.endpoint = endpoint
        self.request_generator = request_generator
        self.concurrency_levels = concurrency_levels

    async def run_load_test(self, duration_seconds: int = 60) -> LoadTestResults:
        results = {}

        for concurrency in self.concurrency_levels:
            print(f"Testing with concurrency: {concurrency}")

            latencies = []
            errors = 0
            total_requests = 0
            start_time = time.time()

            async def make_request(request_id: int):
                nonlocal errors, total_requests
                try:
                    request = self.request_generator(request_id)
                    start = time.time()

                    response = await self.send_request(request)

                    latency = (time.time() - start) * 1000
                    latencies.append(latency)
                    total_requests += 1

                    return response.status_code == 200
                except Exception as e:
                    errors += 1
                    return False

            # Run concurrent requests
            tasks = []
            request_id = 0

            while time.time() - start_time < duration_seconds:
                # Maintain concurrency level
                current_tasks = len([t for t in tasks if not t.done()])
                available_slots = concurrency - current_tasks

                for _ in range(available_slots):
                    if time.time() - start_time >= duration_seconds:
                        break
                    tasks.append(asyncio.create_task(make_request(request_id)))
                    request_id += 1

                # Wait for at least one task to complete
                if tasks:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

            # Calculate stats
            latencies_sorted = sorted(latencies)

            results[concurrency] = LoadTestResult(
                concurrency=concurrency,
                total_requests=total_requests,
                errors=errors,
                error_rate=errors / total_requests if total_requests > 0 else 0,
                min_latency=min(latencies) if latencies else 0,
                mean_latency=statistics.mean(latencies) if latencies else 0,
                p50_latency=latencies_sorted[int(len(latencies) * 0.5)] if latencies else 0,
                p95_latency=latencies_sorted[int(len(latencies) * 0.95)] if latencies else 0,
                p99_latency=latencies_sorted[int(len(latencies) * 0.99)] if latencies else 0,
            )

        return LoadTestResults(results=results)
```

---

## Security Testing

### From Agency Agents - Security Testing

**Security audit capabilities:**
- SAST (Static Application Security Testing)
- DAST (Dynamic Application Security Testing)
- Dependency scanning
- Secrets detection
- Configuration review

**From AI-Generated Code Security Auditor:**
- Hardcoded secrets detection
- Broken access control (RLS issues)
- Prompt injection sinks
- Insecure defaults

**Security scan example:**
```python
class SecurityScanner:
    def __init__(self, code_path: str):
        self.code_path = code_path

    def scan(self) -> SecurityScanResult:
        findings = []

        # Scan for hardcoded secrets
        findings.extend(self.scan_secrets())

        # Scan for security vulnerabilities
        findings.extend(self.scan_vulnerabilities())

        # Scan dependencies
        findings.extend(self.scan_dependencies())

        # Scan configuration
        findings.extend(self.scan_configuration())

        return SecurityScanResult(
            findings=findings,
            severity_counts=self.count_by_severity(findings),
            passed=self.is_clean(findings),
        )

    def scan_secrets(self) -> list[SecurityFinding]:
        findings = []

        secret_patterns = [
            (r'AKIA[0-9A-Z]{16}', "AWS Access Key"),
            (r'gh[pousr]_[A-Za-z0-9_]{36,}', "GitHub Token"),
            (r'sk-[a-zA-Z0-9]{32,}', "API Key (potential)"),
            (r'-----BEGIN.*PRIVATE KEY-----', "Private Key"),
            (r'password\s*=\s*["\'][^"\']{8,}["\']', "Hardcoded Password"),
        ]

        for file_path in self.find_files():
            content = read_file(file_path)

            for pattern, name in secret_patterns:
                for match in re.finditer(pattern, content, re.IGNORECASE):
                    findings.append(SecurityFinding(
                        type="secret",
                        severity="high",
                        name=name,
                        file=file_path,
                        line=content[:match.start()].count('\n') + 1,
                        match=match.group(),
                        recommendation=self.get_secret_recommendation(name),
                    ))

        return findings

    def scan_vulnerabilities(self) -> list[SecurityFinding]:
        findings = []

        vulnerability_patterns = [
            # SQL injection
            (r'execute\(.*%s.*%.*%', "Potential SQL Injection", "high"),
            (r'f"SELECT.*\{.*\}', "Potential SQL Injection in f-string", "high"),

            # XSS
            (r'innerHTML\s*=', "Potential XSS (innerHTML)", "medium"),
            (r'dangerouslySetInnerHTML', "Potential XSS (React)", "medium"),

            # CSRF
            (r'CSRF_ENABLED\s*=\s*False', "CSRF Disabled", "high"),

            # Auth bypass
            (r'@login_required\s*#.*skip', "Login decorator commented out", "high"),
        ]

        for file_path in self.find_files():
            content = read_file(file_path)
            lines = content.split('\n')

            for pattern, name, severity in vulnerability_patterns:
                for i, line in enumerate(lines, 1):
                    if re.search(pattern, line, re.IGNORECASE):
                        findings.append(SecurityFinding(
                            type="vulnerability",
                            severity=severity,
                            name=name,
                            file=file_path,
                            line=i,
                            match=line.strip(),
                            recommendation=self.get_vuln_recommendation(name),
                        ))

        return findings
```

---

## Accessibility Testing

### From Accessibility Auditor

**WCAG compliance checking:**
```python
class AccessibilityTester:
    def __init__(self, url: str | None = None, html: str | None = None):
        self.url = url
        self.html = html
        self.violations = []

    async def test(self) -> AccessibilityReport:
        if self.url:
            # Load page and test
            page = await browser.new_page()
            await page.goto(self.url)
            self.html = await page.content()

        # Run accessibility checks
        self.check_images()
        self.check_forms()
        self.check_color_contrast()
        self.check_headings()
        self.check_landmarks()
        self.check_focus_order()
        self.check ARIA()

        return AccessibilityReport(
            url=self.url,
            total_violations=len(self.violations),
            violations_by_severity=self.count_by_severity(),
            violations=self.violations,
            score=self.calculate_score(),
        )

    def check_images(self):
        """Check images have alt text"""
        images = parse_html(self.html).find_all('img')

        for img in images:
            alt = img.get('alt')
            src = img.get('src', 'unknown')

            if not alt:
                # Check if it's decorative
                if img.get('role') == 'presentation' or img.get('aria-hidden') == 'true':
                    continue

                self.violations.append(AccessibilityViolation(
                    rule="images_redundant_alternate_name",
                    severity="moderate",
                    element=f"img[src={src}]",
                    message="Image is missing alt text",
                    recommendation="Add descriptive alt text or mark as decorative",
                ))
            elif alt and is_decorative_image(img):
                self.violations.append(AccessibilityViolation(
                    rule="images_redundant_alternate_name",
                    severity="minor",
                    element=f"img[src={src}]",
                    message="Decorative image has alt text",
                    recommendation="Remove alt text or use alt='' for decorative images",
                ))

    def check_color_contrast(self):
        """Check color contrast ratios"""
        # Parse CSS and check contrast ratios
        # WCAG AA: 4.5:1 for normal text, 3:1 for large text
        # WCAG AAA: 7:1 for normal text, 4.5:1 for large text

        styles = extract_styles(self.html)

        for rule in styles:
            if 'color' in rule and 'background-color' in rule:
                fg = parse_color(rule['color'])
                bg = parse_color(rule['background-color'])

                if fg and bg:
                    ratio = calculate_contrast_ratio(fg, bg)

                    # Check text elements using these colors
                    elements = find_elements_with_style(self.html, rule)

                    for elem in elements:
                        font_size = get_font_size(elem)
                        is_large = font_size >= 18 or (font_size >= 14 and elem.is_bold)

                        aa_pass = ratio >= (3 if is_large else 4.5)
                        aaa_pass = ratio >= (4.5 if is_large else 7)

                        if not aa_pass:
                            self.violations.append(AccessibilityViolation(
                                rule="color_contrast",
                                severity="serious",
                                element=elem.selector,
                                message=f"Color contrast ratio is {ratio:.1f}:1, needs {3 if is_large else 4.5}:1 for AA",
                                recommendation="Increase contrast between text and background",
                            ))
```

---

## Benchmark Systems

### From Mem0 Benchmarks

**Benchmark scales:**
- **LoCoMo**: Multi-turn conversation memory
- **LongMemEval**: Long-term memory across sessions
- **BEAM (1M)**: 1M token context evaluation
- **BEAM (10M)**: 10M token context evaluation

**Metrics tracked:**
- Accuracy/recall
- Token usage
- Latency (p50, p95)
- Cost efficiency

### From graphify (Benchmarks)

**Graphify benchmark capabilities:**
- Knowledge graph construction speed
- Query performance
- Accuracy of extracted relationships
- Scalability testing

### Custom Benchmark Framework

```python
class BenchmarkSuite:
    def __init__(self, name: str):
        self.name = name
        self.benchmarks: list[Benchmark] = []

    def add(self, benchmark: Benchmark):
        self.benchmarks.append(benchmark)

    async def run_all(self, iterations: int = 10) -> BenchmarkSuiteResult:
        results = []

        for benchmark in self.benchmarks:
            print(f"Running: {benchmark.name}")

            result = await benchmark.run(iterations)
            results.append(result)

            print(f"  Completed: {result.summary()}")

        return BenchmarkSuiteResult(
            suite_name=self.name,
            benchmarks=results,
            total_duration=sum(r.duration for r in results),
        )

    def generate_report(self, result: BenchmarkSuiteResult) -> str:
        """Generate markdown report"""
        report = f"# Benchmark Results: {result.suite_name}\n\n"

        for benchmark_result in result.benchmarks:
            report += f"## {benchmark_result.name}\n\n"
            report += f"- **Iterations**: {benchmark_result.iterations}\n"
            report += f"- **Mean**: {benchmark_result.mean:.4f}s\n"
            report += f"- **Median**: {benchmark_result.median:.4f}s\n"
            report += f"- **p95**: {benchmark_result.p95:.4f}s\n"
            report += f"- **p99**: {benchmark_result.p99:.4f}s\n"
            report += f"- **Min**: {benchmark_result.min:.4f}s\n"
            report += f"- **Max**: {benchmark_result.max:.4f}s\n"
            report += f"- **Std Dev**: {benchmark_result.std_dev:.4f}s\n\n"

        report += f"**Total Duration**: {result.total_duration:.2f}s\n"

        return report
```

---

## Code Examples

### Complete Test Suite Setup
```python
# tests/conftest.py
import pytest
import asyncio
from typing import AsyncGenerator
from playwright.async_api import async_playwright

@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()

@pytest.fixture(scope="session")
async def browser() -> AsyncGenerator:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox"]
        )
        yield browser
        await browser.close()

@pytest.fixture
async def page(browser) -> AsyncGenerator:
    context = await browser.new_context(
        viewport={"width": 1280, "height": 720},
        permissions=["geolocation"]
    )
    page = await context.new_page()
    yield page
    await context.close()

@pytest.fixture
def test_data():
    return {
        "valid_user": {
            "email": "test@example.com",
            "password": "Test123!",
        },
        "invalid_user": {
            "email": "test@example.com",
            "password": "wrong",
        },
    }
```

### API Integration Tests
```python
# tests/api/test_courses.py
import pytest
from httpx import AsyncClient

class TestCourseAPI:
    @pytest.mark.asyncio
    async def test_create_course(self, async_client: AsyncClient, auth_headers: dict):
        """Test creating a new course"""
        response = await async_client.post(
            "/api/courses",
            json={
                "title": "Test Course",
                "topic": "Testing API",
            },
            headers=auth_headers,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["course"]["title"] == "Test Course"
        assert data["course"]["id"] is not None

    @pytest.mark.asyncio
    async def test_get_course(self, async_client: AsyncClient, auth_headers: dict, sample_course: dict):
        """Test retrieving a course"""
        response = await async_client.get(
            f"/api/courses/{sample_course['id']}",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["course"]["id"] == sample_course["id"]

    @pytest.mark.asyncio
    async def test_update_course(self, async_client: AsyncClient, auth_headers: dict, sample_course: dict):
        """Test updating a course"""
        response = await async_client.patch(
            f"/api/courses/{sample_course['id']}",
            json={"title": "Updated Title"},
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["course"]["title"] == "Updated Title"

    @pytest.mark.asyncio
    async def test_delete_course(self, async_client: AsyncClient, auth_headers: dict, sample_course: dict):
        """Test deleting a course"""
        response = await async_client.delete(
            f"/api/courses/{sample_course['id']}",
            headers=auth_headers,
        )

        assert response.status_code == 200

        # Verify deletion
        get_response = await async_client.get(
            f"/api/courses/{sample_course['id']}",
            headers=auth_headers,
        )
        assert get_response.status_code == 404

    @pytest.mark.asyncio
    async def test_unauthorized_access(self, async_client: AsyncClient):
        """Test access without authentication"""
        response = await async_client.get("/api/courses")

        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_validation_errors(self, async_client: AsyncClient, auth_headers: dict):
        """Test input validation"""
        response = await async_client.post(
            "/api/courses",
            json={"title": ""},  # Empty title should fail
            headers=auth_headers,
        )

        assert response.status_code == 400
        data = response.json()
        assert "error" in data
        assert "title" in str(data.get("details", []))
```

### E2E Tests with Playwright
```typescript
// tests/e2e/classroom.spec.ts
import { test, expect } from '@playwright/test';

test.describe('Classroom', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    // Login if needed
    await page.fill('input[name="email"]', 'test@example.com');
    await page.fill('input[name="password"]', 'Test123!');
    await page.click('button[type="submit"]');
    await page.waitForURL('/');
  });

  test('should create a classroom', async ({ page }) => {
    // Navigate to create page
    await page.click('button:has-text("Create Classroom")');

    // Fill in details
    await page.fill('input[name="title"]', 'Test Classroom');
    await page.fill('textarea[name="topic"]', 'Testing Playwright');

    // Submit
    await page.click('button:has-text("Create")');

    // Wait for creation
    await page.waitForURL(/\/classroom\/[\w-]+/);

    // Verify
    await expect(page.locator('h1')).toContainText('Test Classroom');
  });

  test('should play a slide', async ({ page }) => {
    // Navigate to existing classroom
    await page.goto('/classroom/test-classroom');

    // Wait for classroom to load
    await page.waitForSelector('[data-testid="slide"]');

    // Play button
    await page.click('button:has-text("Play")');

    // Verify playback started
    await expect(page.locator('[data-testid="playback-indicator"]'))
      .toBeVisible();

    // Wait for slide to complete
    await page.waitForSelector('[data-testid="slide-complete"]');
  });

  test('should generate classroom from topic', async ({ page }) => {
    // Go to generation page
    await page.goto('/generate');

    // Enter topic
    await page.fill('textarea[name="topic"]', 'Machine Learning Basics');

    // Select options
    await page.check('input[name="includeQuiz"]');
    await page.check('input[name="includeInteractive"]');

    // Start generation
    await page.click('button:has-text("Generate")');

    // Wait for generation progress
    await page.waitForSelector('[data-testid="generation-progress"]');

    // Wait for completion
    await page.waitForSelector('[data-testid="generation-complete"]');

    // Should redirect to classroom
    await expect(page).toHaveURL(/classroom/);
  });

  test('should handle generation failure', async ({ page }) => {
    // Mock API failure
    await page.route(/\/api\/generate/, route => {
      route.fulfill({
        status: 500,
        body: JSON.stringify({ error: "Generation failed" }),
      });
    });

    // Try to generate
    await page.goto('/generate');
    await page.fill('textarea[name="topic"]', 'Test Topic');
    await page.click('button:has-text("Generate")');

    // Should show error
    await expect(page.locator('[data-testid="error-message"]'))
      .toBeVisible();
  });
});
```

### Performance Benchmark
```python
# benchmarks/performance/test_generation.py
import pytest
import time
import statistics
from typing import Callable

class PerformanceBenchmark:
    def __init__(self, name: str, workload: Callable, iterations: int = 100):
        self.name = name
        self.workload = workload
        self.iterations = iterations

    def run(self) -> dict:
        # Warmup
        for _ in range(10):
            self.workload()

        # Measure
        latencies = []
        for _ in range(self.iterations):
            start = time.perf_counter()
            self.workload()
            latencies.append((time.perf_counter() - start) * 1000)

        latencies_sorted = sorted(latencies)

        return {
            "name": self.name,
            "iterations": self.iterations,
            "min_ms": min(latencies),
            "max_ms": max(latencies),
            "mean_ms": statistics.mean(latencies),
            "median_ms": statistics.median(latencies),
            "p50_ms": latencies_sorted[int(len(latencies) * 0.5)],
            "p95_ms": latencies_sorted[int(len(latencies) * 0.95)],
            "p99_ms": latencies_sorted[int(len(latencies) * 0.99)],
            "std_dev_ms": statistics.stdev(latencies) if len(latencies) > 1 else 0,
        }

# Benchmarks
def test_course_generation_performance():
    benchmark = PerformanceBenchmark(
        name="course_generation",
        workload=lambda: generate_course({"topic": "Test", "style": "lecture"}),
        iterations=50,
    )

    results = benchmark.run()

    # Assert performance criteria
    assert results["p95_ms"] < 10000, f"p95 latency {results['p95_ms']}ms exceeds 10s"
    assert results["mean_ms"] < 5000, f"mean latency {results['mean_ms']}ms exceeds 5s"

def test_slide_rendering_performance():
    benchmark = PerformanceBenchmark(
        name="slide_rendering",
        workload=lambda: render_slide(sample_slide()),
        iterations=100,
    )

    results = benchmark.run()

    assert results["p95_ms"] < 1000, f"p95 latency {results['p95_ms']}ms exceeds 1s"
    assert results["mean_ms"] < 500, f"mean latency {results['mean_ms']}ms exceeds 500ms"

def test_search_performance():
    benchmark = PerformanceBenchmark(
        name="memory_search",
        workload=lambda: memory.search("test query", user_id="test-user"),
        iterations=200,
    )

    results = benchmark.run()

    assert results["p95_ms"] < 500, f"p95 latency {results['p95_ms']}ms exceeds 500ms"
    assert results["mean_ms"] < 200, f"mean latency {results['mean_ms']}ms exceeds 200ms"
```

### Evaluation Suite for AI Skills
```python
# evals/skills/test_project_graveyard.py
import pytest
from evals.framework import EvaluationSuite, EvaluationCase

class ProjectGraveyardEval(EvaluationSuite):
    """Evaluation suite for Project Graveyard skill"""

    @pytest.fixture
    def eval_cases(self) -> list[EvaluationCase]:
        return [
            EvaluationCase(
                id="dead_project_simple",
                name="Simple dead project",
                input="I have a side project I started but never finished. It's a todo app.",
                expected_patterns=[
                    "identifies common reasons for abandonment",
                    "provides actionable advice",
                    "analyzes why project died",
                    "suggests whether to revive or abandon",
                ],
                passing_threshold=0.7,
            ),
            EvaluationCase(
                id="dead_project_detailed",
                name="Detailed project with context",
                input="""I started building an e-commerce platform 2 years ago.
                I got as far as user auth, product listings, and a shopping cart.
                I used React for frontend and Node.js for backend.
                I stopped because I couldn't figure out payment integration.
                I've thought about returning to it but keep procrastinating.""",
                expected_patterns=[
                    "identifies specific technical blocker (payment integration)",
                    "analyzes psychological factors (procrastination)",
                    "provides concrete next steps",
                    "considers whether project is worth reviving",
                ],
                passing_threshold=0.8,
            ),
            EvaluationCase(
                id="multiple_projects",
                name="Multiple dead projects",
                input="""I have three unfinished projects:
                1. A mobile app for tracking habits (React Native, 3 months in)
                2. A blog engine (Python/Django, 1 month in)
                3. A game (Unity, 2 weeks in)
                Which should I finish first and why?""",
                expected_patterns=[
                    "analyzes all three projects",
                    "provides reasoning for prioritization",
                    "considers factors like effort remaining, value, interest",
                    "gives specific recommendation",
                ],
                passing_threshold=0.75,
            ),
        ]

    def test_skill_quality(self, skill: AgentSkill, eval_cases: list[EvaluationCase]):
        evaluator = SkillEvaluator(eval_cases)
        result = evaluator.evaluate(skill)

        print(f"\nEvaluation Results for {skill.name}:")
        print(f"  Passed: {result.passed}/{result.total_cases}")
        print(f"  Average Score: {result.average_score:.2f}")

        for case_result in result.case_results:
            status = "✅" if case_result.passed else "❌"
            print(f"  {status} {case_result.case_id}: {case_result.score:.2f}")

        # Assert quality threshold
        assert result.average_score >= 0.75, \
            f"Skill quality {result.average_score:.2f} below threshold 0.75"
        assert result.passed >= result.total_cases * 0.8, \
            f"Only {result.passed}/{result.total_cases} cases passed"
```

### Security Scan in CI
```yaml
# .github/workflows/security-scan.yml
name: Security Scan

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

jobs:
  secrets-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: Gitleaks
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          GITLEAKS_LICENSE: ${{ secrets.GITLEAKS_LICENSE }}

  dependency-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Node.js
        uses: actions/setup-node@v4
        with:
          node-version: '22'

      - name: Install dependencies
        run: npm ci

      - name: npm audit
        run: npm audit --audit-level=high

      - name: Snyk test
        uses: snyk/actions/node@master
        env:
          SNYK_TOKEN: ${{ secrets.SNYK_TOKEN }}

  code-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: CodeQL Analysis
        uses: github/codeql-action/analyze@v3
        with:
          languages: javascript,typescript

  accessibility-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Playwright
        uses: microsoft/playwright-action@v1

      - name: Run accessibility tests
        run: npx playwright test --project=accessibility
```

---

## 📊 Testing Technology Comparison

| Tool/Framework | Keploy | Playwright | pytest | Custom Evals |
|----------------|--------|------------|--------|--------------|
| **Type** | API testing | E2E browser testing | Unit/integration | AI evaluation |
| **Language** | Go, multiple | TypeScript, multiple | Python | Python/any |
| **Focus** | API contracts | UI behavior | Code logic | Model/output quality |
| **Mocking** | Built-in | Network mocking | Mocks/patches | Prompt variations |
| **CI integration** | ✅ | ✅ | ✅ | ✅ |
| **Reporting** | Test results | Screenshots, traces | Detailed reports | Metrics, scores |

---

## 🔑 Key Takeaways for Sangam

### Testing Strategy
1. **Multi-layered testing** (unit, integration, E2E, evaluation)
2. **Evidence-based QA** (screenshots, logs, metrics)
3. **Quality gates** (automated checks before release)
4. **Performance benchmarks** (latency, throughput, resource usage)
5. **Security scanning** (CI-integrated)

### Evaluation for AI Features
1. **Evaluation suites** (test cases with expected patterns)
2. **Self-improving** (evaluations drive improvements)
3. **Benchmark tracking** (compare versions, track improvements)
4. **Multiple metrics** (accuracy, latency, tokens, cost)

### Test Automation
1. **CI parallelization** (faster feedback)
2. **Deterministic tests** (minimize flakes)
3. **Trace-driven debugging** (easy failure diagnosis)
4. **Screenshot comparisons** (visual regression)

### Quality Metrics
1. **Coverage** (code, scenarios, edge cases)
2. **Performance** (latency percentiles, throughput)
3. **Security** (vulnerabilities found/fixed)
4. **Accessibility** (WCAG compliance)
5. **Reliability** (error rates, uptime)

---

*This documentation captures testing/evaluation patterns from multiple open-source projects for integration into Sangam.*
