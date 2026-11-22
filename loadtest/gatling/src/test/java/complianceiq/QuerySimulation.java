package complianceiq;

import static io.gatling.javaapi.core.CoreDsl.*;
import static io.gatling.javaapi.http.HttpDsl.*;

import io.gatling.javaapi.core.*;
import io.gatling.javaapi.http.*;
import java.time.Duration;

/**
 * Gatling scenario for G1 / M5 (HTML report in target/gatling).
 * Run: mvn gatling:test -DbaseUrl=http://ALB_DNS -Dusers=50 -DdurationSec=600
 */
public class QuerySimulation extends Simulation {

  String baseUrl = System.getProperty("baseUrl", "http://localhost:8080");
  int users = Integer.getInteger("users", 50);
  int durationSec = Integer.getInteger("durationSec", 600);
  int timeoutSec = Integer.getInteger("timeoutSec", 300);

  HttpProtocolBuilder protocol = http.baseUrl(baseUrl)
      .contentTypeHeader("application/json")
      .acceptHeader("application/json");

  FeederBuilder<Object> questions = jsonFile("questions.json").circular();

  ScenarioBuilder scn = scenario("ComplianceIQ query")
      .during(Duration.ofSeconds(durationSec)).on(
          feed(questions)
              .exec(http("POST /query")
                  .post("/query")
                  .body(StringBody("{\"question\": \"#{question}\"}"))
                  .requestTimeout(Duration.ofSeconds(timeoutSec))
                  .check(status().is(200), jsonPath("$.disclaimer").exists())));

  {
    setUp(scn.injectOpen(rampUsers(users).during(Duration.ofSeconds(10))))
        .protocols(protocol)
        .assertions(global().responseTime().percentile(95.0).lte(3000),
                    global().successfulRequests().percent().gte(99.0));
  }
}
