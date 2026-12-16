import 'package:flutter_test/flutter_test.dart';
import 'package:greencity_ops/app/app.dart';
import 'package:material_ui/material_ui.dart';

import 'fixtures.dart';

Future<Fixture> launchFixture(WidgetTester t, String role) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(360, 800);
  addTearDown(t.view.reset);
  final f = Fixture([role]);
  await t.pumpWidget(OpsApp(session: f.session));
  await t.pumpAndSettle();
  await t.enterText(find.byType(TextField).first, 'synthetic');
  await t.enterText(find.byType(TextField).last, 'test-only');
  await tap(t, 'Đăng nhập');
  expect(t.takeException(), isNull);
  return f;
}

Future<void> tap(WidgetTester t, String label) async {
  final button = find.text(label).last;
  await t.ensureVisible(button);
  await t.pumpAndSettle();
  await t.tap(button);
  await t.pumpAndSettle();
}
