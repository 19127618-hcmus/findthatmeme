"""Bảng nhóm nghĩa tiếng Việt cho tìm kiếm (dùng ở app/semantic.py), do Claude biên soạn.

Mỗi dòng: `tên nhóm ~ nhóm gần nghĩa, nhóm gần nghĩa: từ, từ, ...`
- Các từ trong một nhóm coi như cùng nghĩa. Quan hệ "~" tính hai chiều: tìm nhóm này ra thêm nhóm kia, xếp sau.
- Khớp theo cụm dài nhất, nên cụm mang nghĩa khác phải có mặt ở nhóm đúng của nó
  ("buồn cười" ở nhóm buồn cười thì không bị hiểu là "buồn"). Cụm không nên hiểu theo nghĩa nào thì để ở IGNORE.
- Một từ được ở nhiều nhóm. Viết thường, đúng dấu.
"""

GROUPS = """
lo lắng ~ sợ hãi, hoang mang, căng thẳng, chột dạ: lo, lo âu, lo sợ, lo ngại, lo lắm, lo quá, lo xa, bất an, bồn chồn, thấp thỏm, sốt ruột, nóng ruột, đứng ngồi không yên, nơm nớp, phập phồng, băn khoăn, trăn trở, áy náy trong lòng, overthinking, nghĩ nhiều, toát mồ hôi, đổ mồ hôi, mồ hôi hột, cắn móng tay, anxiety, worried, anxious
sợ hãi ~ hoang mang, giật mình: sợ, sợ quá, sợ sệt, sợ vãi, hãi, hoảng sợ, hoảng, hoảng hốt, hoảng loạn, khiếp sợ, kinh hãi, khiếp vía, run sợ, run rẩy, sợ xanh mặt, sợ vãi linh hồn, hốt hoảng, rén, nhát, nhát gan, nhát cáy, hèn, teo, lạnh teo, sợ bị mắng, sợ con người, co rúm, ám ảnh, rùng mình, nổi da gà, ét o ét, trái đất nguy hiểm quá, cảnh giác, dè chừng, nín thở, scared, panic, afraid
hoang mang ~ bối rối, khó hiểu, ngơ ngác: hoang mang quá, hoang mang tột độ, hoang mang style, bàng hoàng, choáng, choáng váng, choáng ngợp, rối bời, rối trí, rối não, rối như tơ vò, mất phương hướng, không biết làm sao, không biết phải làm gì, hoảng, hoảng loạn, chuyện gì đang xảy ra, chuyện gì vậy, chóng mặt, quay cuồng, hoa mắt
bối rối ~ xấu hổ, ngơ ngác: lúng túng, khó xử, lúng ta lúng túng, ngượng nghịu, gượng gạo, ngại ngùng, bất tiện, awkward, sượng, sượng trân, sượng sùng, không biết nói gì, ngập ngừng, ấp úng, đơ người, ái ngại, kẹt giữa hai người, bị kẹp giữa, tiến thoái lưỡng nan, confused, e dè
khó hiểu ~ ngơ ngác, thắc mắc, bất ngờ: không hiểu, không hiểu gì, không hiểu nổi, chả hiểu gì, chẳng hiểu gì, chưa hiểu, ủa, ủa gì vậy, ủa vậy hả, là sao, sao vậy, hả, hả cái gì, gì vậy, gì vậy má, gì dạ má, gì má, cái gì, cái gì cơ, cái gì đây, nói gì vậy má, nói gì cơ, mày nói gì, cảnh giới gì đây, kỳ quặc, kỳ lạ, lạ lùng, vô lý, vô lý vừa phải thôi, trông sai sai, có gì đó sai sai, sai sai, bí hiểm, khó hỉu, wtf, what, confused, mèo hỏi chấm, hỏi chấm, dấu hỏi, chấm hỏi
ngơ ngác ~ đơ, ngốc nghếch: ngơ, ngơ ngơ, ngáo ngơ, ngớ người, ngẩn người, ngẩn ngơ, ngu ngơ, bỡ ngỡ, ngố, ngố tàu, mặt ngố, lú, lú lẫn, ngáo, vô tri, não loading, não chưa load, mèo loading, đang load, não không theo kịp, não đình công, clueless
đơ: đứng hình, đơ người, mặt đơ, đơ toàn tập, chết lặng, cứng họng, hoá đá, hóa đá, tê liệt, treo máy, lag, loading, đang load, não loading, não chưa load, mèo loading, não đình công, nhìn vô định, thất thần, đờ đẫn, đờ người
thắc mắc ~ nghi ngờ, tò mò, hỏi han: hỏi, câu hỏi, hỏi chấm, dấu hỏi, chấm hỏi, cho hỏi, tại sao, vì sao, hỏi ngu, là sao, có ý kiến, why
bất ngờ ~ khó tin, giật mình: vkl, vcl, vl, vãi l, vãi cả l, vãi nồi, vãi đạn, đậu xanh, ngạc nhiên, sốc, shock, kinh ngạc, ngỡ ngàng, sửng sốt, sững sờ, bật ngửa, há hốc, há hốc mồm, á đù, ồ, wow, bất ngờ chưa, không ngờ, nghe tin sốc, trợn mắt, ối giời ơi, ối dồi ôi, trời ơi, trời đất ơi, ôi trời, oh my god, oh shit, omg, vãi, vãi lồn, vãi chưởng, vãi cả, ghê vậy, giả vờ ngạc nhiên, trầm trồ, surprised, shocked
khó tin ~ nghi ngờ: không thể tin được, không thể tin nổi, không tin nổi, không tin, không tin được, tin được không, có tin được không, thật không, thật không đó, thật luôn hả, thật luôn, thật á, thật hả, thế à, ảo thật đấy, ảo thật, ảo ma, unbelievable, đùa à, giỡn hả, really
giật mình ~ sợ hãi: hết hồn, hú hồn, giật nảy mình, hú vía, giật bắn, thót tim, hù, dọa ma
chột dạ ~ xin lỗi, bị bắt quả tang, sợ hãi: có tật giật mình, tật giật mình, giật mình thon thót, nhột, bị nói trúng tim đen, trúng tim đen, đánh trống lảng, huýt sáo cho qua, lảng tránh, bị lộ, lộ rồi, guilty
bị bắt quả tang: bắt quả tang, bị bắt gặp, bị phát hiện, bị lộ, lộ rồi, lòi đuôi, thấy điều không nên thấy, lỡ mồm, lỡ lời
căng thẳng ~ áp lực, nghiêm túc: căng, căng quá, căng rồi, căng như dây đàn, nghẹt thở, hồi hộp, ngộp thở, nín thở, nghiêm trọng, nguy cấp, gay cấn, stress, tense
áp lực ~ mệt mỏi, công việc: stress, quá tải, ngộp, ngộp thở, áp lực cưới, áp lực đồng trang lứa, peer pressure, đời xay, bị đời xay, tôi bị xay, vừa làm vừa khóc, ngập đầu, cho thở với, burnout, xả stress, đè nén
buồn ~ khóc, đau lòng, tuyệt vọng, cô đơn, chán nản, trầm tư: buồn bã, buồn rầu, buồn thiu, buồn hiu, buồn đời, buồn man mác, buồn quá, buồn bực, rầu, rầu rĩ, sầu, sầu đời, u sầu, sầu muộn, ủ rũ, ủ ê, suy, suy vl, sad, sad boy, emo, u ám, âm u, tâm trạng, tâm trạng tệ, deep, tủi, tủi thân, chạnh lòng, nỗi buồn đàn ông, ánh mắt buồn, trầm cảm, trầm cảm cười, đời buồn, méo mặt, mếu, xị mặt, nhạc violin buồn, sao đời tôi khổ thế, cười như mếu, đọc truyện buồn, tụt mood, down mood, tội nghiệp, đáng thương
khóc ~ đau lòng: mắt đỏ, khóc lóc, khóc thét, khóc nhè, khóc ròng, khóc thầm, khóc lụt nhà, khóc trong đêm, khóc vì em, nằm khóc, rơi lệ, rơi nước mắt, nước mắt, lau nước mắt, cười trong nước mắt, rưng rưng, mắt đỏ hoe, mắt ươn ướt, ướt gối, muốn khóc, sắp khóc, vừa khóc xong, nức nở, sụt sùi, thút thít, mếu, mếu máo, gào khóc, huhu, hic, cry, crying, ôm mặt khóc, pepe khóc, xem phim khóc
đau lòng ~ thất tình, tủi thân: đau, đau khổ, đau đớn, đau quá, đau tim, khổ, khổ sở, tổn thương, tổn thương rồi, dễ tổn thương, bị tổn thương, tan nát cõi lòng, tan vỡ, xót xa, nhói, nhói lòng, chua chát, chua xót, cay đắng, uất nghẹn, ôm ngực, bản án lương tâm, hurt, cười trong đau khổ, cười mà đau
tủi thân ~ uất ức, bị bỏ rơi, buồn: tủi, tủi hờn, chạnh lòng, ấm ức, đáng thương, tội nghiệp, không ai thương, dễ tổn thương, thiệt thòi, tội quá, thương thân
cô đơn ~ độc thân, bị bỏ rơi: cô độc, một mình, lẻ loi, lạc lõng, đơn côi, hiu quạnh, bơ vơ, trống vắng, trống rỗng, ngồi một mình, solo, không có bạn, không ai chơi cùng, tự kỷ, nhậu một mình, cười một mình, không ai thương, lonely, alone
bị bỏ rơi: bỏ rơi, bị ra rìa, ra rìa, bị bơ, bị cho ra rìa, bị đuổi ra khỏi nhà, bị lãng quên, bị xa lánh, bị phớt lờ, ngủ ngoài cửa, bị phản bội, sao mày nỡ
tuyệt vọng ~ bất lực, buồn, thất bại: vô vọng, hết hy vọng, hết hi vọng, hết cứu, toang, toang rồi, thôi xong, chết rồi, thôi chết, xong đời, xong phim, tiêu rồi, tàn đời, sụp đổ, gục ngã, gục, gục tường, buông xuôi, sống không nổi, chán đời, chán sống, đường cùng, bế tắc, cứu, cứu tôi, hopeless, despair
bất lực ~ cạn lời, bỏ cuộc: bó tay, chịu, chịu thua, chịu luôn, chịu chết, hết cách, hết thuốc chữa, không còn cách nào, đành chịu, cam chịu, chịu trận, chịu đựng, bất lực nhìn, vô dụng, vô phương cứu chữa, than trời, facepalm, thở dài, helpless
cầu cứu ~ tuyệt vọng: cứu, cứu với, cứu tao, kêu cứu, cíu, cíu cíu, giúp với, sos, help, help me
cạn lời ~ chê bai, đơ: hết nói nổi, không nói nên lời, câm nín, chán không buồn nói, không còn gì để nói, cạn ngôn, hết lời, lạy luôn, lạy, ba chấm, chịu luôn, bó tay, cringe, ngao ngán, facepalm, mèo cạn lời, chẳng ra thể thống gì, không ra thể thống gì, không ra gì, khó đỡ, speechless, ngán ngẩm
bỏ cuộc: bỏ cuộc chơi, từ bỏ, đầu hàng, xin hàng, buông bỏ, buông xuôi, chịu thua, nghỉ khoẻ, dẹp, thôi bỏ đi, bỏ đi, give up
chán nản ~ mệt mỏi, thất vọng, lười: chán, chán quá, chán đời, chán chường, chán ngắt, chán ghét, chán ngán, buồn chán, nản, nản lòng, nản chí, oải, ngao ngán, vô vị, nhạt nhẽo, nhạt, thở dài, mặt chán đời, mèo chán đời, ủ rũ, tẻ nhạt, bored, boring
thất vọng ~ buồn, thất bại: hụt hẫng, vỡ mộng, tụt hứng, tụt mood, bị hớ, quê xệ, không như mong đợi, kỳ vọng và thực tế, trên mạng và ngoài đời, mạng ảo đời thật, đời không như mơ, ảnh và ngoài đời, sao mày nỡ, disappointed
thất bại ~ tuyệt vọng: thua, thua cuộc, thua lỗ, thi rớt, trượt, rớt môn, phá sản, sai lầm, dở tệ, fail, phế, vô dụng, phản tác dụng, giải pháp tồi, cắt tóc hỏng, ăn kiêng thất bại, thảm hại, thê thảm, tàn tạ
mệt mỏi ~ buồn ngủ, chán nản: mệt, mệt quá, mệt lử, mệt rồi, mệt lè lưỡi, mệt với đời, mệt với con người, nghe mệt quá, kiệt sức, kiệt quệ, đuối, đuối sức, rã rời, bơ phờ, phờ phạc, hết pin, hết năng lượng, uể oải, lờ đờ, mắt lờ đờ, tàn tạ, nát, thở không nổi, thở dốc, kiệt quệ tinh thần, ngất, xỉu, lả, đừ, oải, vật vã, nằm vật vạ, mắt thâm quầng, tired, exhausted
buồn ngủ ~ thức khuya, ngủ: ngái ngủ, thèm ngủ, thiếu ngủ, gà gật, gật gù, lim dim, díu mắt, ngáp, sụp mí, ngủ gật, muốn đi ngủ, mèo buồn ngủ, mới ngủ dậy, mắt thâm quầng, sleepy
ngủ: đi ngủ, ngủ nướng, ngủ say, ngủ như chết, ngủ tiếp đây, ngủ há mồm, ngủ ngồi, ngáy, chúc ngủ ngon, ngủ ngon, không muốn dậy, nằm ườn, sleep, giấc ngủ, đánh giấc
thức khuya: mất ngủ, khó ngủ, thức đêm, cú đêm, đêm khuya, trằn trọc, khuya rồi chưa ngủ, thức trắng, cày đêm, thức khuya nhắn tin, khóc trong đêm, ăn đêm, ăn khuya, insomnia
lười ~ nghỉ ngơi, trì hoãn: không muốn đi làm, không muốn đi học, không muốn làm gì, chả muốn làm gì, éo muốn làm, lười biếng, lười nhác, biếng nhác, làm biếng, nằm ườn, chúa tể lười, không muốn dậy, lười tập, éo làm gì cả, không làm gì cả, trốn việc, ăn không ngồi rồi, lazy
trì hoãn: để mai tính, để mai, từ từ tính, nước đến chân mới nhảy, câu giờ, mai làm, còn sớm chán, mai giảm cân, dây dưa, lần lữa, sát giờ
nghỉ ngơi ~ bình yên, ngủ: thứ bảy, chủ nhật, thư giãn, thư thái, chill, xả hơi, xả stress, nghỉ lễ, cuối tuần, nghỉ phép, tận hưởng, chữa lành, đi chữa lành, mát xa, massage, tẩm quất, đấm lưng, thảnh thơi, relax, du lịch, hưởng thụ
bình yên ~ bình tĩnh, tu hành: yên bình, thanh thản, an nhiên, nhẹ nhõm, nhẹ lòng, thanh tịnh, tĩnh tâm, tịnh tâm, healing, chữa lành, peaceful, ngắm hồ, ngồi thiền, thiền
bình tĩnh ~ bất cần, bình yên: bình tĩnh nào, bình tĩnh bạn ơi, bình thản, điềm tĩnh, điềm nhiên, thản nhiên, tỉnh bơ, hít sâu, nén giận, từ từ, từ từ đã, từ từ thôi, nói nhẹ nhàng thôi, ngồi xuống nói chuyện, kiên nhẫn, nhịn, calm, lạnh lùng, mặt lạnh, mặt tỉnh bơ
bất cần ~ phớt lờ, lạnh lùng: kệ, kệ mày, kệ đời, kệ đời ăn đã, kệ nó, mặc kệ, mặc kệ đời, mặc đời, đếch quan tâm, không quan tâm, éo quan tâm, chả quan tâm, ai quan tâm, ai hỏi, ừ rồi sao, ờ rồi sao, rồi sao, thì sao, rồi sao nữa, không sợ, buông bỏ, vô tư, muốn làm gì thì làm, whatever, dont care, lì lợm, mặt lì
phớt lờ ~ lạnh lùng: bơ, bơ đẹp, giả ngơ, giả điếc, làm ngơ, ngó lơ, lơ đẹp, seen, seen không rep, không rep, không trả lời, nhìn đi chỗ khác, ignore
lạnh lùng: phũ, phũ phàng, lạnh nhạt, vô cảm, vô tâm, vô tình, thờ ơ, hờ hững, dửng dưng, cold
tức giận ~ khó chịu, cay cú, chửi, doạ nạt, đánh nhau: hung hăng, dựng lông, giận, giận dữ, giận quá, bực, bực bội, bực mình, bực tức, bực quá, buồn bực, cáu, cáu gắt, cáu kỉnh, cáu bẳn, tức, tức quá, tức điên, điên, điên tiết, điên máu, nổi điên, nổi giận, nổi khùng, nổi đoá, nổi nóng, nổi cáu, nóng máu, nóng tính, sôi máu, lộn ruột, phẫn nộ, bức xúc, cọc, cọc cằn, mình cọc, quạu, quạu quọ, cục súc, hậm hực, hầm hầm, sân si, khùng, hăng máu, gào, gào thét, gầm gừ, xù lông, tức quá đập phím, đập bàn phím, mất bình tĩnh, mất kiểm soát, giận tím người, xả giận, nén giận, đừng để tôi cọc, angry, mad, rage, ức chế, hằm hằm
khó chịu ~ chán nản, ghét: không chịu nổi, hết chịu nổi, khó ở, khó ưa, không vui, nhăn nhó, nhăn mặt, cau có, cau mày, nhíu mày, nhíu mắt, ngứa mắt, ngứa tai, gai mắt, bất mãn, bứt rứt, tới tháng, annoyed, phiền, phiền phức, phiền quá, làm phiền
cay cú ~ ghen tị: cay, cay thật, cay vãi, cay mũi, ấm ức, hậm hực, tức tối, tức anh ách, không phục, ghim, để bụng, thù dai, salty
uất ức ~ oan ức, bất công: ấm ức, uất hận, uất nghẹn, tức tưởi, nghẹn ngào, nhẫn nhục, oan quá, bức xúc
oan ức ~ bất công, chối tội: oan, oan quá, bị oan, em bị oan, bị mắng oan, đổ oan, đổ lỗi, đổ thừa, bị đổ thừa, minh oan, thanh minh, phân bua
bất công: không công bằng, đời bất công, thiên vị, phân biệt đối xử, công bằng ở đâu, đòi công bằng, trả lại công bằng, đi tìm công lý, công lý, công bằng, unfair
giận dỗi ~ làm nũng, tủi thân: dỗi, hờn, hờn dỗi, giận hờn, hờn mát, không chịu, hổng chịu, phụng phịu, bĩu môi, chu môi, trề môi, khó dỗ, dỗ em đi, nói lẫy, cuối cùng cũng dỗi
ghét ~ ghê tởm, khinh thường: ghét bỏ, căm ghét, căm thù, thù, thù ghét, hận, không ưa, không thích, chán ghét, nhìn là thấy ghét, ghét người yêu nhau, ghét tụi yêu nhau, hate
ghê tởm: ghê, ghê quá, kinh, kinh tởm, kinh dị, tởm, tởm lợm, gớm, gớm ghiếc, buồn nôn, mắc ói, ói, nôn, nôn oẹ, ọe, muốn ói, bốc mùi, thối, hôi, thúi quá, bịt mũi, mùi gì vậy, ai xì hơi, xì hơi vào mặt, sến quá, disgusting, eww
khinh thường ~ chê bai, mỉa mai, kiêu ngạo, liếc: khinh, khinh bỉ, khinh ra mặt, khinh khỉnh, coi thường, xem thường, coi khinh, cười khinh, dè bỉu, nhìn bằng nửa con mắt, nhìn đểu, nhìn từ trên xuống, mèo khinh bỉ, thượng đẳng, rác rưởi, disdain, contempt
chê bai ~ mỉa mai, phán xét: chê, chê ỏng chê eo, chê bôi, dìm hàng, dìm, bĩu môi, trề môi, dở, dở tệ, tệ, tệ hại, lố lăng, xàm, body shaming, chê mập, phèn, quê mùa, cringe, cùi bắp, sến, bớt xạo, không ngon
mỉa mai ~ trêu chọc, cà khịa: châm biếm, chế giễu, chế nhạo, giễu cợt, nhạo báng, khen đểu, cười đểu, cười khẩy, cười nửa miệng, nhếch mép, cười vào mặt, móc mỉa, đá đểu, xỉa xói, sarcasm, tự giễu, tự trào
cà khịa ~ trêu chọc, khiêu khích: khịa, xỏ xiên, đá xéo, nói móc, khen đểu, châm chọc, kháy, nói kháy, cười vào mặt, rap diss
trêu chọc ~ chơi khăm: trêu, trêu ghẹo, trêu ngươi, trêu tức, chọc, chọc ghẹo, chọc quê, ghẹo, giỡn, đùa, đùa giỡn, lêu lêu, lè lưỡi, thè lưỡi, nhây, nhờn, lờn mặt, bị trêu, tease, cợt nhả
lầy lội ~ buồn cười, trêu chọc: lầy, lầy quá, nhảm, nhảm nhí, hài nhảm
chơi khăm ~ gian xảo: troll, sắp troll, chơi xỏ, chơi đểu, phá, phá đám, phá đồ, phá bĩnh, bày trò, nghịch ngợm, tinh nghịch, tinh quái, chơi ngu, xúi dại, mắc bẫy, gài bẫy, bẫy, bị lừa, lừa, prank
khiêu khích ~ doạ nạt, thách thức: gây sự, kiếm chuyện, gây hấn, cà khịa, nhìn gì, mày nói ai, thích gì, láo, láo này, hỗn, bố láo, mất dạy, hỗn láo, hỗn xược, xấc xược, hống hách, nói lại coi, nói lại xem, nói nữa đi, bớt nói lại, bé mà láo
thách thức: thách, thách đấu, dám không, ngon nhào vô, nhào vô, solo, pk, thử xem, tin tao chém không, dọa ai, không sợ, challenge
doạ nạt ~ đánh, bắt nạt: cầm liềm, cho mày chết, nhắm bắn, doạ, dọa, doạ đánh, đe doạ, đe dọa, hăm doạ, hù doạ, hù, dọa nạt, cảnh cáo, chờ đó, đợi đấy, liệu hồn, mày xong rồi, tao đấm, no đòn, đang nhìn mày đấy, để ý đấy, chuẩn bị xử, xử, xử nó, đừng lại gần, tránh xa tao ra, động vào là chết, im lặng hoặc chết, nói nữa tao tát, chĩa súng, cầm dao, kề dao, mài dao, hung dữ, threat, sát khí
bắt nạt ~ đánh: bị xâu xé, chui háng, bị bắt nạt, ăn hiếp, ức hiếp, đè đầu cưỡi cổ, cưỡi đầu cưỡi cổ, leo lên đầu, ngồi lên đầu, đội mông lên đầu, trấn lột, bạo hành, đánh hội đồng, khống chế, bị khống chế, ép buộc, bị ép, bị ép buộc, thao túng tâm lý, bully, toxic, áp đảo
đánh ~ đánh nhau: tát, vả, đấm, đấm phát, đá, đập, tẩn, bem, táng, đánh đập, uýnh, bị đánh, ăn đòn, ăn đấm, ăn tát, ăn vả, no đòn, đè ra đánh, vả miệng, vả cho tỉnh, tát cho tỉnh, tát lật mặt, cốc đầu, bị cốc đầu, ký đầu, phi dép, ném dép, mẹ phi dép, bóp cổ, túm cổ, túm đầu, kẹp cổ, khoá cổ, bạo lực, người yêu đánh, đấm vào mặt, đánh bạn, slap, punch, bạt tai, ăn dép, bị vả, tát lưng, đánh đòn, bị phang dép, đấm liên hoàn
đánh nhau ~ cãi nhau: đánh lộn, đấm nhau, choảng nhau, combat, war, ẩu đả, hỗn chiến, giằng co, vật nhau, đi đánh nhau, đánh hội đồng, đấm bốc, chị em đánh nhau, mèo đánh nhau, chuẩn bị chiến, kéo quân, xông vào, bay vào, gọi hội, gọi đồng bọn, viện binh, kungfu, võ, thủ thế, fight
cãi nhau ~ chửi, tức giận: cãi, cãi lộn, tranh cãi, tranh luận, đôi co, lời qua tiếng lại, xích mích, cãi nhau với người yêu, drama, khẩu chiến, argue
chửi ~ mắng, tức giận: chửi bới, chửi thề, chửi tục, chửi lộn, văng tục, nói tục, quát, quát tháo, hét vào mặt, cút, cút đi, biến đi, đi chết đi, đồ tồi, ngón giữa, giơ ngón giữa, ngón tay thối, kính thưa con mẹ mày, tổ bà tụi nó, éo, đồ hư hỏng, đồ ích kỷ, đậu má, đm, vcl, swear
mắng ~ chửi, dạy dỗ: la, bị la, mắng mỏ, bị mắng, trách, trách mắng, trách móc, la mắng, la rầy, khiển trách, phê bình, bị chửi, đi làm bị chửi, sếp mắng, nhắc nhở, phạt, bị phạt, phạt nặng, ăn chửi, nghe chửi, scold
dạy dỗ: dạy đời, dạy bảo, giáo huấn, từ từ chỉ bảo, khuyên, khuyên nhủ, khuyên thật lòng, lời khuyên, nghe anh nói này, nghe tao nói nè, nghe tao đi, bài học, lên lớp, đạo lý, nói đạo lý, triết lý, giải thích
im lặng ~ bí mật, cạn lời: im, im đi, im ngay, im lặng đi, im mồm, câm, câm mồm, câm miệng, suỵt, ngậm mồm, bịt miệng, bịt mồm, chặn môi, đừng nói nữa, thôi đừng nói nữa, nói ít thôi, không nói nhiều, đừng nói gì cả, đừng nói ra, im nghe tao nói, trật tự, yên lặng, shut up, silence
bí mật ~ thì thầm: giữ bí mật, đừng nói ra, đừng nói với ai, bí ẩn, bí hiểm, ẩn ý, ra hiệu ngầm, che giấu, lén lút, secret
thì thầm ~ hóng chuyện: nói nhỏ, nói nhỏ nghe nè, rỉ tai, nói xấu, nói xấu sau lưng, nói xấu tao à, xì xào, ác quỷ thì thầm, mách lẻo, whisper
hóng chuyện ~ tò mò, nói chuyện: hàng xóm, hóng, hóng hớt, hóng drama, hóng biến, đi hóng, ngồi hóng, hóng phốt, drama, drama thối, mùi drama, phốt, bóc phốt, nhiều chuyện, tám chuyện, bà tám, buôn chuyện, buôn dưa lê, bà hàng xóm, ngồi xem kịch hay, ăn hóng chuyện, ngồi ăn hóng chuyện, ăn vặt hóng chuyện, kể nghe coi, kể tiếp đi, nghe kể tiếp đi, đọc comment dạo, chó hóng, gossip, hít drama
tò mò ~ rình, thắc mắc: hiếu kỳ, ngó, ngó nghiêng, ló đầu, hé cửa, soi, soi mói, soi kỹ, để xem nào, nhìn kỹ, chăm chú, curious
rình ~ lén lút: rình rập, rình mò, đi rình, nhìn lén, nhìn trộm, stalk, theo dõi, dò xét, canh chừng, xem trộm điện thoại, check điện thoại người yêu, chụp lén, spy
lén lút: vụng trộm, giấu giếm, ăn vụng, lén, đánh lén, thậm thụt, sneaky
nói chuyện: đọc tin nhắn, phát biểu, xin phát biểu, trò chuyện, nói chuyện đàng hoàng, nhắn tin, tâm sự, nghe tâm sự, thủ thỉ, giãi bày, trút bầu tâm sự, tán gẫu, chat, nói, talk
nghi ngờ ~ khó tin, dò hỏi, liếc: nghi, nghi nghi, nghi vấn, hoài nghi, đáng ngờ, khả nghi, đa nghi, ngờ vực, nheo mắt, mèo nheo mắt, mùi xạo, có gì đó sai sai, trông sai sai, sus, suspicious, dò xét
dò hỏi: tra hỏi, tra khảo, bị tra khảo, chất vấn, tra hỏi, khai mau, thẩm vấn, hỏi cung, phỏng vấn, ai nhắn đấy, ai gọi đấy, đi với ai, đi đâu đấy, mày làm gì đấy, nói thật đi, ai làm đâu, mày là ai, thằng nào đây, trả lời anh đi
hỏi han ~ quan tâm: hỏi thăm, có chuyện gì, ổn không, ổn không đấy, khoẻ không, sao thế, dạo này sao rồi
liếc ~ khinh thường: liếc mắt, liếc xéo, lườm, lườm nguýt, lừ mắt, nguýt, nhìn đểu, chó liếc, mèo liếc, side eye, nhìn gì, liếc ngang, liếc dọc, liếc nhìn, liếc háy, lườm cháy mặt, nhìn xéo, nhìn khinh, háy
phán xét ~ chê bai: đánh giá, soi mói, nhận xét, phán, judge, tòa tuyên án, bình phẩm, soi
gian xảo ~ lừa dối, đắc ý: gian, gian manh, mưu mô, mưu kế, âm mưu, tính kế, nham hiểm, thâm, thâm hiểm, xảo quyệt, xảo trá, đểu, đểu cáng, mặt đểu, mặt gian, ranh ma, láu cá, cáo già, cười gian, cười nham nhở, ý đồ xấu, ý đồ đen tối, tất cả đã nằm trong dự tính của tao, nằm trong dự tính, kế hoạch, thế lực ngầm, cao tay, đen tối, sly, evil
lừa dối ~ nói dối, giả tạo: lừa, lừa đảo, bị lừa, lừa ai, lật lọng, sói đội lốt cừu, treo đầu dê bán thịt chó, camera lừa dối, tự lừa dối bản thân, tự lừa mình, đừng tự lừa dối, scam, cheat
nói dối ~ giả tạo: nói xạo, xạo, xạo quá, bớt xạo, xạo lồn, điêu, nói điêu, điêu toa, bịa, bịa chuyện, bốc phét, chém gió, chém, nổ, ba hoa, phét, nói phét, nói láo, nói khoác, xàm, nói nhảm, dối trá, mùi xạo, lie, liar
giả tạo ~ giả nai, gượng cười: giả trân, giả dối, giả vờ, diễn, diễn sâu, đóng kịch, làm màu, ra vẻ, thảo mai, sống ảo, yếu đuối giả tạo, cười giả trân, hai mặt, đạo đức giả, bề ngoài hiền lành, tỏ ra hiền lành, giả vờ ổn, giả vờ ngạc nhiên, fake
giả nai ~ chối tội: giả vờ vô tội, ngây thơ, em ngây thơ lắm, giả vờ không biết, giả ngu, giả bộ, tôi có biết gì đâu, em hiền lắm, em ngoan mà, ngoan mà, vô tội, ngây thơ vô số tội, tỏ ra hiền lành, innocent
chối tội: làm gì sai, chối, chối bay chối biến, không phải tao, không phải tôi, không phải em, tôi vô can, vô can, ai làm gì, ai làm đâu, em có làm gì đâu, giơ tay chối tội, đánh trống lảng, bào chữa, biện minh, viện cớ, lấy cớ, phủ nhận, tôi có biết gì đâu, deny
gượng cười ~ xấu hổ, kìm nén: cười gượng, gượng, chó cười gượng, cười trừ, cười méo mặt, cười như mếu, nụ cười công nghiệp, cười trong đau khổ, cười trong nước mắt, cười mà đau, cười ngoài mặt khóc trong lòng, ngoài cười trong khóc, trầm cảm cười, cười công nghiệp
kìm nén ~ gượng cười, chịu đựng: tao ổn, tôi ổn, em không sao, không sao, tôi không sao, giả vờ ổn, cố tỏ ra bình thường, che giấu cảm xúc, ngoài cứng trong mềm, gồng, nén giận, nén, nhịn, hít sâu, tự an ủi, im fine
chịu đựng ~ áp lực: cam chịu, chịu trận, nhẫn nhịn, nhịn, cắn răng chịu, bấm bụng, nhẫn nhục, sống qua ngày, gồng gánh, gồng
vui vẻ ~ cười, hào hứng, hạnh phúc, ăn mừng: vui, vui quá, vui sướng, vui mừng, vui như tết, vui quá xá, mừng, mừng rỡ, hí hửng, hớn hở, phấn khởi, khoái, khoái chí, sung sướng, sướng, thích, thích thú, thích quá, toe toét, tung tăng, yêu đời, yeah, happy, tươi tắn, rạng rỡ, có gì vui, năng lượng tích cực
hạnh phúc ~ yêu đương, thoả mãn: hạnh phúc quá, viên mãn, mãn nguyện, ấm áp, ấm lòng, vui sướng, tan chảy, sung túc
cảm động ~ hạnh phúc, khóc: cảm động quá, xúc động, xúc động quá, nghẹn ngào, cảm kích, rưng rưng xúc động, mừng phát khóc, touched, emotional
thoả mãn ~ ngon, hả hê: thỏa mãn, mãn nguyện, đã quá, phê, phê pha, phê quá, sướng, thưởng thức, tận hưởng, cho đã, hài lòng, ưng, ưng ý, satisfied
hả hê ~ đắc ý, đáng đời: hả dạ, khoái chí, cười hả hê, sướng rơn, đã nư, cười trên nỗi đau người khác, đáng đời, cho chừa, vừa lòng
đáng đời: cho chừa, chừa chưa, đáng lắm, đáng kiếp, vừa lắm, nghiệp quật, quả báo, nhân quả, tự làm tự chịu, karma, mày xong rồi, dừa lắm, dừa cái tội, dừa lòng
cười ~ buồn cười: cười lớn, cười to, cười hô hố, cười lên, cười sặc, cười toe toét, cười tủm tỉm, cười híp mắt, cười nhe răng, cười như điên, cười như dở, cười dại, cười đau bụng, cười thầm, haha, hahaha, há há, hehe, hí hí, hihi, kkk, tít mắt, cười xỉu, cười bể bụng, mèo cười, chó cười, laugh, lol, smile
buồn cười: buồn cười quá, mắc cười, hài, hài hước, tấu hài, hài vãi, tếu, dí dỏm, funny, cười đau bụng, cười xỉu, cười sặc
hào hứng ~ mong chờ, vui vẻ: háo hức, phấn khích, hứng khởi, hứng thú, rạo rực, kích động, quẩy, hăng hái, cháy hết mình, thú vị, thú vị đấy, excited
ăn mừng ~ thành công, chúc mừng: mừng, tiệc tùng, party, quẩy, dzô, ăn khao, khao, celebrate
chúc mừng ~ khen, lễ tết: chúc, vỗ tay, chúc mừng sinh nhật, sinh nhật, happy birthday, lời chúc, congrats, hoan hô
khen ~ ngầu, nịnh: khen ngợi, tuyệt vời, tuyệt, giỏi, giỏi quá, xuất sắc, đỉnh, đỉnh cao, đỉnh cao vậy, đỉnh của chóp, đỉnh quá, xịn, xịn xò, hay, hay quá, vỗ tay, nể, nể phục, thán phục, ngưỡng mộ, khâm phục, bái phục, tâm phục khẩu phục, quá đỉnh, good job, trầm trồ, được khen, 10 điểm, ra gì đấy, amazing, hoan hô
đắc ý ~ kiêu ngạo, thành công: tự đắc, đắc thắng, đắc chí, vênh, vênh váo, vênh mặt, vểnh mặt, hí hửng, nhếch mép, biết ngay mà, thấy chưa, smug, hehe, tự mãn
kiêu ngạo ~ khoe khoang, khinh thường: chảnh, chảnh choẹ, chảnh chó, sang chảnh, kiêu, kiêu căng, ngạo mạn, tự cao, tự cao tự đại, tự đắc, tự phụ, thượng đẳng, hống hách, ta đây, ra vẻ, làm giá, khinh khỉnh, sợ mà vẫn chảnh, đanh đá, vênh váo, arrogant, bề trên
khoe khoang ~ giàu: khoe, khoe giàu, khoe mẽ, flex, làm màu, thể hiện, nổ, sĩ, sĩ diện, chém gió, tự hào, sống ảo, xinh chưa, đẹp chưa, show off
tự tin ~ ngầu, quyết tâm: tự tin quá, mạnh mẽ, bản lĩnh, yêu bản thân, body positive, cứ để tao, để tao lo, lo gì, dễ ợt, ez, ez game, đơn giản, quá dễ, confident
ngầu ~ khen: cool, cool ngầu, chất, chất chơi, chất lừ, slay, hào quang, dân chơi, đẳng cấp, đẳng cấp khác, cao thật, cao siêu, phong cách, swag, giang hồ, chuẩn đàn ông, hổ báo, caption chất
thành công ~ ăn mừng: thắng, thắng rồi, chiến thắng, thắng lợi, đắc thắng, đỉnh núi, đột phá cảnh giới, lên đỉnh, win, winner, đậu, đỗ, trúng số, lên đời, success
quyết tâm ~ cố gắng: quyết liệt, quyết đoán, dứt khoát, xung phong, quyết chí, nghiêm túc, chiến, chiến thôi, chơi luôn, hùng hổ, determined
cố gắng ~ động viên: cố, ráng, nỗ lực, cố lên, kiên trì, có công mài sắt, có ngày nên kim, chăm chỉ, siêng năng, phấn đấu, cày, cày cuốc, tập trung, try hard
động viên ~ an ủi, cố gắng: cố lên, cổ vũ, khích lệ, mạnh mẽ lên, vỗ vai, vỗ vai động viên, vỗ lưng, ủng hộ, fighting, cheer up
an ủi ~ quan tâm, ôm: dỗ dành, vỗ về, dỗ, xoa dịu, chia buồn, vỗ lưng, vỗ vai, lại đây tao thương, anh hiểu mà, đồng cảm, thấu hiểu, tự an ủi, thương thương, comfort
quan tâm ~ yêu thương: chăm sóc, lo cho, hỏi thăm, để ý, che chở, bảo kê, bảo vệ, care
xin lỗi ~ hối hận, cầu xin: sorry, xin lỗi mà, xin lỗi em, tạ lỗi, nhận lỗi, em sai rồi, biết lỗi rồi, có lỗi, làm sai, có tội, em xin lỗi, hối lỗi, tha lỗi, con lạy mẹ, xin tha, tha cho em, khoanh tay xin lỗi, thành khẩn, apologize
hối hận ~ đau lòng: ân hận, hối tiếc, tiếc, tiếc nuối, hối lỗi, tội lỗi, ăn năn, sám hối, sám hối đi, day dứt, cắn rứt, áy náy, bản án lương tâm, giá như, ước gì, biết thế, biết vậy, lỡ rồi, regret
cầu xin ~ làm nũng, cầu nguyện: cho em xin miếng, đừng mắng, đừng mắng em, xin, van xin, năn nỉ, xin xỏ, nài nỉ, van nài, van lạy, xin mà, xin đó, xin đấy, đi mà, cho em đi mà, cho em xin, tha cho em, xin tha, lạy, quỳ lạy, vái lạy, con lạy mẹ, cho em ra, thả em ra, đừng mà, please, beg, mua cho em đi, tha thiết
cầu nguyện ~ tu hành, mong chờ: khấn, khấn vái, cúng, cúng bái, vái, vái lạy, vái trời, lạy trời, lạy chúa, cầu trời, cầu trời khấn phật, cầu may, cầu mưa, chắp tay, amen, thành kính, hành lễ, xin vía, ước, ước gì, tâm linh, pray
tu hành ~ bình yên: đi tu, xuất gia, xuống tóc, nhà sư, sư thầy, thầy chùa, hoà thượng, hòa thượng, sư, chùa, phật, mô phật, a di đà phật, adidaphat, nam mô, chào kiểu nhà sư, bần tăng, thí chủ, thiện tai, thiếu lâm, tu tiên, tu tâm, giác ngộ, khai sáng, mèo đi tu, thiền, ngồi thiền, đường tăng, ăn chay, monk
tôn giáo ~ cầu nguyện: chúa, nhân danh chúa, kinh thánh, thánh giá, lạy chúa, amen, giáo phái, trừ tà, thanh tẩy, tà ma ngoại đạo
ma quỷ ~ sợ hãi: ma, quỷ, quỷ dữ, ác quỷ, ma nhập, quỷ ám, ma cà rồng, quỷ tha ma bắt, trừ tà, bùa ngải, bùa, halloween, tà ma ngoại đạo, ghost, kinh dị
xấu hổ ~ bối rối: ngại, ngại quá, ngại ngùng, ngượng, ngượng ngùng, ngượng chín mặt, mắc cỡ, thẹn, thẹn thùng, e thẹn, e lệ, bẽn lẽn, rụt rè, nhút nhát, đỏ mặt, quê, quê quá, quê độ, quê xệ, nhục, nhục nhã, nhục quá, độn thổ, muốn độn thổ, mất mặt, muối mặt, bẽ mặt, không dám nhìn, shy, embarrassed, ê mặt
nịnh ~ khen, làm nũng: nịnh nọt, nịnh thối, nịnh bợ, thảo mai, dạ dỗ ngọt, lấy lòng, dẻo miệng, vâng dạ, rõ thưa sếp, dỗ ngọt, bợ đỡ
làm nũng ~ đáng yêu, giận dỗi: nũng, nũng nịu, nhõng nhẽo, mè nheo, vòi vĩnh, ăn vạ, bám người, dính như sam, người yêu bám, quấn quýt, mèo mắt to, mắt long lanh, đòi ôm, làm trò, trẻ con đòi quà
đáng yêu: dễ thương, cute, cưng, cưng quá, cưng xỉu, cưng quá muốn bóp, đội mũ đáng yêu, nựng, nựng má, bóp má, bị nựng, xinh, xinh xắn, kawaii, ngoan, ngoan ngoãn, em bé, bé con, độc nhưng cute, nguy hiểm mà dễ thương, mặt bánh bao
hiền lành: hiền, hiền khô, ngoan, ngoan ngoãn, hiền hậu, lương thiện, vô hại, em hiền lắm, em ngoan mà, ngoan mà, nghe lời, biết điều, hổ báo mà hiền, lịch sự, lịch thiệp, từ bi
xinh đẹp ~ sống ảo: đẹp, đẹp trai, đẹp gái, trai đẹp, gái đẹp, hotboy, hot girl, hotgirl, xinh, xinh chưa, đẹp chưa, quý ông, quý bà, vẻ đẹp của em, visual, điệu, điệu đà, soái ca, handsome, beautiful, pretty
sống ảo: selfie, tự sướng, chụp ảnh, chụp hình, chụp ảnh nào, check in, tạo dáng, pose, filter, app chỉnh ảnh, ảnh đại diện, avatar, góc chụp sai, sai góc chụp, camera lừa dối, ảnh dìm, người yêu chụp ảnh, chụp ảnh chung, sống ảo leo núi, mở nhầm camera trước, mèo selfie, photo
yêu đương ~ yêu thương, thả thính, cặp đôi, si tình: yêu, đang yêu, tình yêu, hẹn hò, người yêu, bồ, ghệ, ny, bạn trai, bạn gái, em yêu anh, yêu nhiều, yêu anh nhất, yêu nhiều hơn, valentine, rung động, cảm nắng, crush, tình tứ, thính, tia lửa tình yêu, tình yêu giật điện, ngôn tình, love, simp, nắm tay
yêu thương ~ ôm: thương, thương yêu, thương quá, cưng chiều, chiều chuộng, trân trọng, ấm áp, trái tim, thả tim, tim, thương em, yêu quý, thân thiết, lại đây tao thương, wholesome, ngọt ngào, trìu mến
cặp đôi ~ cơm chó: người yêu, vợ chồng, đôi lứa, tình nhân, anh em, có đôi có cặp, couple, tình tứ, quấn quýt, yêu nhau lắm cắn nhau đau
cơm chó ~ ghen tị, độc thân: cẩu lương, phát cẩu lương, ăn cẩu lương, ghét người yêu nhau, ghét tụi yêu nhau, bóng đèn, kỳ đà cản mũi, người thứ ba, làm kỳ đà, ngứa mắt
si tình ~ nhớ nhung, tán tỉnh, yêu đương: simp, simp lỏ, simp chúa, lụy, luỵ, lụy tình, u mê, mê, mê mẩn, mê mệt, mê trai, mê gái, say đắm, say mê, đợi crush, crush, đợi chờ, liếm màn hình, liếm điện thoại
thả thính ~ tán tỉnh, quyến rũ: thính, dính thính, thính nhạt, đá mắt, nháy mắt, mèo nháy mắt, đưa đẩy, lả lơi, nhìn mắt anh, thả tim, flirt, wink
tán tỉnh ~ thả thính, tỏ tình: tán, tán gái, tán trai, cưa, cưa cẩm, cua gái, cua trai, gạ, gạ gẫm, dụ dỗ, dụ, làm quen, gạ tình, theo đuổi, hẹn hò, flirting, nhắn tin với crush, tôi muốn hẹn hò nghiêm túc với em, hẹn hò nghiêm túc
tỏ tình: thổ lộ, bày tỏ, cầu hôn, em yêu anh, nói lời yêu, tôi muốn hẹn hò nghiêm túc với em, hẹn hò nghiêm túc, confess, thật lòng
quyến rũ ~ dâm dê: gợi cảm, sexy, nằm quyến rũ, lả lơi, mời gọi, dụ dỗ, tư thế khó đỡ, hot, seduce
dâm dê ~ gạ tình: dâm, mặt dâm, dê, dê già, dê xồm, biến thái, háo sắc, nứng, thứ nứng, nghĩ bậy, tâm hồn đen tối, đầu óc đen tối, bậy bạ, đen tối, sàm sỡ, 18+, damdang, gạ gẫm, dirty mind, horny, hứng, trứng, ngứa mông, mông, pervert
gạ tình: gạ gẫm, rủ rê lên giường, cưỡng hôn, gỡ quần
ôm ~ hôn: ôm ấp, ôm nhau, ôm chặt, ai cho ôm, ôm gấu bông, ôm cái nào, ôm một cái, hug, ôm cổ, ôm ghì, ôm hôn, ôm chầm, cần được ôm
hôn: thơm, thơm má, hôn cái coi, hun, hun cái coi, đòi hôn, cưỡng hôn, chu môi, kiss, chụt
nhớ nhung ~ mong chờ, cô đơn: nhớ, nhớ em, nhớ anh, nhớ em nhiều, nhớ em nhìu, nhớ quá à, nhớ người yêu, nhớ người yêu cũ, nhớ nhà, nhớ mẹ, yêu xa, hoài niệm, xem lại ảnh cũ, kỷ niệm, luyến tiếc, hồi đó, miss you, chờ người yêu, chờ anh về, chờ mẹ về, xa nhà
thất tình ~ buồn, bị cắm sừng: chia tay, bị đá, chờ ngày chia tay, tan vỡ, người yêu cũ, thấy người yêu cũ, crush có người yêu, bị từ chối, đơn phương, yêu đơn phương, friendzone, chia tay rồi, vỡ tim, tan nát, heartbreak, ex, uống cho đỡ buồn, mượn rượu giải sầu
bị cắm sừng ~ ghen, lừa dối: cắm sừng, mọc sừng, ai cắm sừng, ngoại tình, lăng nhăng, phản bội, tiểu tam, trà xanh, người thứ ba, đánh ghen, bắt cá hai tay, badboy, bad boy, trai hư, sở khanh, cheating
ghen ~ ghen tị: ghen tuông, nổi máu ghen, người yêu ghen, máu ghen, đánh ghen, chiếm hữu, đánh dấu chủ quyền, giữ người yêu, hoạn thư, jealous, check điện thoại người yêu, ai nhắn đấy
ghen tị: ghen tỵ, ganh tị, ganh tỵ, ganh ghét, đố kỵ, đố kị, gato, ghen ăn tức ở, thèm muốn, ước gì là tao, nhìn đồ ăn người ta, con nhà người ta, envy
độc thân ~ cô đơn: ế, ế chồng, ế vợ, fa, f.a, cẩu độc thân, hội độc thân, chiến binh độc thân, chưa có người yêu, thuê người yêu, solo, không có người yêu, không ai yêu, single, tết ko dẫn được ai về
cưới xin ~ gia đình: cưới, đám cưới, kết hôn, lấy chồng, lấy vợ, bao giờ lấy chồng, bao giờ lấy vợ, giục cưới, áp lực cưới, xem mắt, dẫn người yêu về, dắt bồ về, ra mắt, wedding
sợ vợ ~ gia đình: báo cáo vợ, nghe lời vợ, đội vợ lên đầu, vợ quản, vợ mắng, gia trưởng, quỹ đen, nóc nhà
gia đình: bố mẹ, ba má, cha mẹ, mẹ, bố, má, ông bà, con cái, vợ, chồng, vợ chồng, mẹ chồng, mẹ chồng nàng dâu, nàng dâu, bố mẹ hỏi, mẹ gọi dậy, mẹ phi dép, con chung, chị em, về quê, cơm nhà, family, mẹ mắng
bạn bè ~ rủ rê: bạn, bạn thân, hội bạn, hội bạn thân, bạn thân toxic, anh em, anh em chí cốt, chí cốt, tri kỷ, anh em trong nhà, anh em xã hội, đồng đội, đồng chí, đồng bọn, đây là bạn tao, hiểu ý nhau, tụ tập, họp nhóm, hội đồng, cạ cứng, chiến hữu, friend, bestie
rủ rê ~ nhậu: rủ, rủ nhậu, bị rủ rê, bị lôi kéo, đi chơi, ai rủ đi chơi không, đi nhậu, vào đi anh em, vào đây, ra đây làm vài cốc, mời vào, lại đây, ra đây, đi không, đi cà phê, gọi hội, xúi, xúi dại, xúi giục
nhậu ~ đồ uống: nhậu nhẹt, say, say xỉn, say rượu, xỉn, bia, bia hơi, rượu, uống rượu, uống bia, dzô, trăm phần trăm, lai rai, ngà ngà, quán nhậu, đi nhậu, không say không về, ngửa cổ dốc chai, mượn rượu giải sầu, uống cho đỡ buồn, rượu và thuốc lá, ra đây làm vài cốc, mèo nhậu, mèo say, cá sấu nhậu, cạn ly, drunk, beer
hút thuốc: thuốc lá, thuốc lào, làm điếu thuốc, điếu thuốc, phì phèo, vape, mèo hút thuốc, rượu và thuốc lá, smoke, smoking
đồ uống: cà phê, cafe, trà sữa, trà, uống trà, uống trà sữa, trà đá, uống nước, giải khát, hút rột rột, nhâm nhi, ống hút, thèm trà sữa, mèo uống trà sữa, coffee
đói ~ ăn, thèm: đói quá, đói bụng, đói meo, xin ăn, đòi ăn, chờ ăn, sắp được ăn, ăn gì giờ, ánh mắt đói khát, mèo đói, hungry, nhịn đói
thèm ~ ăn, ngon: thèm thuồng, chảy nước miếng, chảy dãi, liếm mép, thèm thịt, thèm trà sữa, thèm ăn, nhỏ dãi, nhìn đồ ăn người ta, nhìn ngon, thèm iphone, crave
ăn ~ ngon: đồ ăn, ăn uống, đang ăn, ăn cho đã, đi ăn, ăn sáng, ăn trưa, ăn tối, ăn khuya, ăn đêm, ăn mì, mì tôm, mì cay, mì ly, tô mì, ăn vặt, ăn snack, snack, xúc xích, nấu ăn, no, no căng bụng, đang nhai, ăn từ từ thôi, cho ăn đi, ăn mảnh, ăn ké, ăn vụng, mèo ăn mì, kem, que kem, cơm, phở, bún, food, eat, kệ đời ăn đã, ăn no rồi mới yêu, cơm nhà
ngon ~ khen: ngon quá, ngon vãi, ngon lành, ngon miệng, bổ dưỡng, thưởng thức, delicious, yummy
chán ăn: khó ăn, nuốt không nổi, không muốn ăn, bỏ ăn, không ngon, ráng ăn, bị ép ăn, dở
giảm cân ~ béo, tập thể dục: ăn kiêng, eat clean, ăn rau, giảm cân ăn rau, lại rau à, mai giảm cân, ăn kiêng thất bại, giảm béo, giữ dáng, ăn chay, diet
béo: chật quá, mập, mập mạp, mũm mĩm, béo ú, béo phì, tăng cân, lên cân, chubby, mập là mập, mèo béo, mèo mập, tròn vo, mỡ, fat, mập ú, ú, ú nu, ú nần, béo mập, béo tròn, tròn quay, tròn ủm, phì, phát phì, heo mập
tập thể dục: tập gym, gym, thể dục, tập luyện, tập yoga, yoga, lười tập, vươn vai, thể thao, chạy bộ, workout, exercise
nghèo ~ tiền bạc, tiết kiệm: hết tiền, cháy túi, ví rỗng, viêm màng túi, sạch túi, rách, không một xu, không có tiền, túng thiếu, nghèo khổ, nghèo rớt mồng tơi, khố rách áo ôm, mùi nghèo, cuối tháng, hết lương, ăn mì cả tuần, hết tiền mua kem, bị vặt tiền, giỗ ví, broke, poor, lúa, rỗng túi
tiết kiệm: keo kiệt, ki bo, bủn xỉn, kẹt xỉ, tính toán chi li, hà tiện
tiền bạc ~ lương, đòi nợ: tiền, tiền đâu, số dư tài khoản, tính tiền, em ơi tính tiền, giá cả, hoá đơn, hóa đơn, nhìn thấy hoá đơn, trả tiền đây, đưa tiền đây, chi tiêu, tiêu tiền, bill, money, tính hết rồi, chuyển khoản
lương ~ công việc: tiền lương, nhận lương, lương về, lương về rồi đi, chờ lương, nhìn lương, hết lương, tăng lương, thưởng tết, salary, lãnh lương
giàu: giàu có, đại gia, nhiều tiền, phú bà, phú ông, khoe giàu, tổng tài, tiểu thư, tiểu thư đanh đá, rich, tỷ phú, hào phóng, vung tiền, bao hết, hào sảng
đòi nợ ~ nợ nần, doạ nạt: đòi nợ tới, đòi tiền, trả tiền đây, đưa tiền đây, siết nợ, trả nợ, tiền đâu, xã hội đen, nợ máu trả máu
nợ nần ~ nghèo: nợ, trốn nợ, mắc nợ, ngập trong nợ, thiếu nợ, vay tiền, mượn tiền, vỡ nợ, debt
mua sắm: mua, shopping, săn sale, chốt đơn, đi siêu thị, đi chợ, mua cho em đi, order, đặt hàng
công việc ~ sếp, deadline: đi làm, làm việc, công sở, văn phòng, dân văn phòng, nhân viên văn phòng, nhân viên, nhân viên mới, tăng ca, ot, chạy việc, cày như trâu, làm trâu làm ngựa, trâu ngựa, tan làm, đi làm bị chửi, đi làm như đi tù, họp, họp hành, họp khẩn, báo cáo, quy trình làm việc, quy trình dự án, tiến độ dự án, dự án, sáng thứ hai, thứ hai, hội đồng quản trị, work, office, kpi, đồng nghiệp
nghỉ việc ~ công việc: thất nghiệp, bỏ việc, xin nghỉ, đuổi việc, bị đuổi việc, sa thải, layoff, không đi làm, nghỉ làm, quit
sếp ~ mắng: sếp gọi, sếp gọi lên nói chuyện, sếp nhắn, đọc email sếp, rõ thưa sếp, sếp mắng, chủ toạ, sếp tổng, boss, quản lý, leader, tổng tài
deadline ~ áp lực, học tập: chạy deadline, deadline dí, ngập deadline, trễ deadline, trễ hạn, nước rút, chạy bài, đồ án, todo, gấp, gấp rút, cày đêm, hạn chót, dí
học tập ~ thi cử: học, học bài, đi học, bài tập, bài tập lớn, sinh viên, học sinh, trường học, học không vô, học bài quá thú vị, bội thực kiến thức, thầy cô, cô giáo, thầy giáo, ôn thi, sách tiếng việt, study, school, trốn học
thi cử: thi, mùa thi, ôn thi, thi rớt, kiểm tra, điểm thấp, điểm kém, rớt môn, học lại, qua môn, exam
công nghệ: máy tính, điện thoại, ngồi máy tính, bàn phím, bàn phím cơ, gõ phím, gãy phím, hỏng bàn phím, liệt phím, phím cách, iphone, wifi, mất mạng, tra google, tìm kiếm google, xem điện thoại, nằm bấm điện thoại, nghiện điện thoại, laptop, app, bị khoá nick
lập trình ~ công nghệ: code, coder, lập trình viên, dev, bug, fix bug, debug, it, programmer
chơi game: game, game thủ, gamer, liên quân, liên minh, rank, leo rank, top 1, gánh team, cày game
mong chờ ~ nhớ nhung: chờ, chờ đợi, đợi, đợi chờ, ngóng, ngóng trông, hóng, trông chờ, mong, mong ngóng, trông mong, hy vọng, hi vọng, chờ xem, để xem nào, waiting, wait
thích thú ~ vui vẻ: khoái, hứng thú, tâm đắc, thú vị, thú vị đấy, học bài quá thú vị, vui tai vui mắt
trầm tư ~ cô đơn, buồn: suy tư, suy nghĩ, suy ngẫm, suy ngẫm sự đời, trầm ngâm, đăm chiêu, nghĩ ngợi, ngẫm nghĩ, nghĩ về cuộc đời, nhìn lại đời mình, để nghĩ xem, nhìn trần nhà, ngước nhìn trời, chống cằm, nhìn xa xăm, overthinking, thinking
ngộ ra ~ khen: vỡ lẽ, giác ngộ, à thì ra, ờ ha, hiểu ra, khai sáng, chợt nhận ra, sáng mắt ra, hiểu rồi, eureka, ngộ
từ chối ~ phản đối: từ chối thẳng thừng, vui vẻ từ chối, không, không đời nào, không đồng ý, tao không đồng ý, thôi khỏi, thôi, thôi thôi, miễn, không chịu, không được, không được đâu, hong được đâu, khum, còn lâu, đừng hòng, không thích, bị từ chối, đẩy ra, no, nope, reject
phản đối ~ ngăn cản: không đồng ý, tao không đồng ý, phản bác, phản biện, không chấp nhận, không chấp nhận được, biểu tình, disagree, phản kháng, chống cự, vùng vẫy
ngăn cản ~ từ chối: cấm, cấm đụng, dừng lại, dừng, stop, khoan, khoan đã, khoan đã nào, từ từ đã, can ngăn, chặn, đừng, đừng mà, cản, đừng có giỡn, đủ rồi, bị cấm túc
đồng ý: ok, oke, okie, ừ, ờ, ờm, vâng, dạ, tuân lệnh, duyệt, đồng tình, chấp nhận, chấp nhận đi, chốt, gật đầu, nhất trí, tán thành, biểu quyết, chuẩn, chuẩn luôn, đúng, đúng rồi, agree, yes, rõ thưa sếp, để tao lo
xua đuổi ~ chửi, từ chối: đuổi, đuổi đi, cút, cút đi, biến, biến đi, tránh ra, đi ra, lối này, tránh xa tao ra, đừng lại gần, phắn, lượn, né, get out
bỏ chạy ~ sợ hãi: chạy, chạy trốn, chạy mất, chạy mất dép, chuồn, chuồn lẹ, tẩu thoát, đi trốn, trốn thoát, trốn việc, trốn nợ, né, né tránh, lặn, lặn mất tăm, run away, cao chạy xa bay, phóng đi, co giò chạy, vắt chân lên cổ
chào hỏi: chào, xin chào, chào bạn, hello, hi, hế lô, giơ tay chào, vẫy tay, chào ngày mới, chào buổi sáng, buổi sáng, mèo chào, tôi nè, có mặt, điểm danh, giới thiệu bạn, chào mừng, mời vào, thân thiện, good morning
tạm biệt: bye, bái bai, bai bai, chào tạm biệt, hẹn gặp lại, đi đây, goodbye, chia xa
chào cờ ~ nghiêm túc: chào đảng, chào nghiêm, đứng nghiêm, nghiêm trang, đồng chí, ánh sáng của đảng, bò đỏ, quân đội, báo cáo, chính trị, kính trọng, salute, tuân lệnh
nghiêm túc: nghiêm nghị, nghiêm, đàng hoàng, nói chuyện đàng hoàng, nghiêm trang, nghiêm trọng, đừng có giỡn, không đùa, serious
cảm ơn: cám ơn, cảm tạ, biết ơn, đội ơn, tri ân, thanks, thank you, tks
công an ~ pháp luật: cảnh sát, công an tới, báo công an, lên phường, bắt, bắt nó đi, bị bắt, bị bắt đi, police, giang hồ
pháp luật ~ đi tù: tòa án, toà án, ra tòa, quan tòa, thẩm phán, tuyên án, tòa tuyên án, kết án, tử hình, xử tội, công lý, không khoan hồng, luật sư, kiện, court
đi tù ~ công an: tù, ở tù, bóc lịch, bị giam, nhà tù, song sắt, thăm nuôi, bị nhốt, mèo trong tù, bị cấm túc, nhốt, jail, prison
giang hồ ~ doạ nạt: côn đồ, băng đảng, xã hội đen, hổ báo, trẻ trâu, bảo kê, cướp, trấn lột, bắt cóc, khủng bố, đầu gấu, cầm gậy, cầm súng, gangster
trả thù: trả đũa, báo thù, phục thù, rửa hận, quân tử trả thù, nợ máu trả máu, thù dai, ghim, ăn miếng trả miếng, đợi đấy, chờ đó, mài dao, mài giáo, mài vũ khí, âm thầm chuẩn bị, revenge
tham lam ~ ích kỷ: tham, tham ăn, tham thì thâm, tất cả là của tao, được voi đòi tiên, đòi hết, giành phần, giành giật, tranh giành, của tao, đồ của tao, chiếm hữu, khu này của tụi tao, greedy
ích kỷ: đồ ích kỷ, ăn mảnh, không chia, mày chỉ biết nghĩ đến mày, chỉ biết nghĩ đến bản thân, giữ khư khư, selfish
điên khùng ~ ngốc nghếch: điên, khùng, điên dại, điên loạn, ngáo, ngáo đá, dở hơi, dở người, hâm, tâm thần, thần kinh, chó điên, phát điên, mất trí, cười như điên, cười như dở, cười dại, crazy, khác người, độc lạ
ngốc nghếch: ngốc, ngu, ngu ngốc, đần, đần độn, khờ, khờ khạo, ngớ ngẩn, vô tri, ngu si, trẻ trâu, não cá vàng, chơi ngu, stupid, dumb, đãng trí, hay quên, quên
hiểu lầm: hiểu nhầm, nhầm, nhầm lẫn, lộn, nhầm người, misunderstanding
hét ~ tức giận, sợ hãi: la hét, hét lên, gào, gào thét, la làng, thét, á, á á, á á á, aaaa, mèo hét, mèo gào, hamster hét, bé gái hét, hét vào mặt, khóc thét, scream
lễ tết: tết, về quê ăn tết, sau tết, vui như tết, noel, giáng sinh, trung thu, lì xì, năm mới, valentine, halloween, holiday
thời tiết nóng: nóng, nóng quá, nắng, nắng nóng, trời nắng, mùa hè, dạo này nắng quá, giải nhiệt, đón nắng, tắm nắng, chào mặt trời, chói quá, hot weather
thời tiết lạnh: lạnh, lạnh quá, rét, rét run, mùa đông, trời lạnh, gió mùa, tuyết, sưởi ấm, máy sưởi, ấm áp, đội mũ len, cóng, cold weather
mưa ngập: mưa, ngập lụt, ngập, ngập nước, hà nội ngập, lội nước đi làm, lụt, bão, ngâm nước, trâu ngâm nước, rain, flood
đi vệ sinh: đi ị, mắc ị, nhịn ị, buồn đi vệ sinh, đau bụng, tào tháo đuổi, toilet, mắc đái, buồn ỉa, tiêu chảy, wc
ốm: bệnh, bị bệnh, ốm đau, cảm cúm, sốt, giác hơi, đau lưng, đau đầu, đau bụng, bệnh viện, sick
âm nhạc: hát, ca hát, nhảy, nhảy múa, múa, hát karaoke, karaoke, rapper, bắn rap, ban nhạc, bìa album, đánh đàn, đánh piano, rap diss, boogie woogie, music, dance
trưởng thành ~ mệt mỏi: người lớn, người trưởng thành, đàn ông trưởng thành, trải đời, đời chìm nổi, cuộc đời, từng trải, adulting
già: bà già, ông già, bà già gân, bà cụ non, lớn tuổi, già rồi, old
gầy: gầy gò, gầy nhom, gầy guộc, gầy trơ xương, ốm nhom, ốm nhách, da bọc xương, skinny, gầy còi, còi, còi cọc, ốm o, gầy yếu, gầy như que củi
cơ bắp ~ tập thể dục: vạm vỡ, lực lưỡng, cuồn cuộn, sáu múi, 6 múi, đô con, to con, muscular, lực sĩ, bắp tay, khoe cơ bắp, body
hói: hói đầu, đầu hói, trọc, đầu trọc, trọc lóc, trọc đầu, bald
lùn: lùn tịt, nấm lùn, thấp bé, chân ngắn, nhỏ con, bé tí, nhỏ xíu, bé xíu, một mẩu
cao: cao kều, cao ngồng, cao lêu nghêu, chân dài, tall
bụng bự ~ béo: bụng to, bụng phệ, bụng mỡ, bụng bia, to bụng, béo bụng, khoe bụng, mỡ bụng
mặt to ~ béo: mặt bự, mặt tròn, má phính, má bánh bao, mặt bánh bao, mặt mâm, mặt béo
đầu to: đầu bự, to đầu
mắt to: mắt tròn, mắt tròn xoe, mắt to tròn, mắt long lanh, mắt lồi, tròn mắt, to mắt, big eyes
mắt nhỏ: mắt hí, mắt ti hí, ti hí, híp mắt, mắt híp, nheo mắt
xấu ~ chê bai: xấu xí, xấu quá, xấu điên, xấu lạ, xấu trai, xấu gái, mặt xấu, làm mặt xấu, chụp xấu, ảnh dìm, ugly
mặt lem: lem luốc, lem nhem, mặt lem nhem, mặt dơ, mặt bẩn
sún răng ~ nhe răng: sún, mất răng, cười sún răng, răng sún
nhe răng: khoe răng, hở răng, cười hở răng, cười nhe răng, nhe nanh, nhe răng nanh, răng nanh, răng người, răng giả
cắn: đớp, táp, ngoạm, gặm, nhai, cắn xé, cắn yêu, cắn nhau, bite
liếm ~ lè lưỡi: liếm tay, liếm mép, liếm môi, lick
lè lưỡi: thè lưỡi, le lưỡi, lêu lêu, mệt lè lưỡi, làm mặt quỷ
há mồm: há miệng, há mỏ, há hốc, há hốc mồm, há to mồm, ngủ há mồm, ngoác mồm, mồm to
trợn mắt ~ bất ngờ: trố mắt, trợn tròn mắt, trợn trừng, mở to mắt, tròn mắt, mắt trợn, trừng mắt
nhìn chằm chằm ~ liếc: nhìn chăm chú, nhìn trân trân, nhìn không chớp mắt, nhìn thẳng, nhìn chòng chọc, stare
nghiêng đầu: ngoẹo đầu, nghẹo đầu, vẹo đầu, quẹo đầu, nghiêng cổ, mèo nghiêng đầu
cau mày ~ khó chịu: nhíu mày, nhăn mày, chau mày, nhăn mặt, nhăn nhó, cau có
cúi đầu: cúi mặt, cúi gằm, cúi gằm mặt, gục đầu, gục mặt
ngước nhìn: nhìn lên, ngước lên, ngước mắt, ngước mặt, ngửa mặt, ngửa cổ
quay lại nhìn: quay đầu lại, quay lại, ngoái nhìn, ngoái lại, ngoái đầu
quay mặt đi ~ giận dỗi: quay lưng, ngoảnh mặt, quay đi, ngoảnh đi
che mặt: bịt mắt, che mắt, ôm mặt, úp mặt, bịt mặt, giấu mặt, ôm mặt khóc, lấy tay che mặt
ôm đầu: vò đầu, vò đầu bứt tai, bứt tóc, ôm đầu gào thét
giơ tay ~ chào hỏi: vẫy tay, giơ hai tay, giơ tay lên, giơ tay chào, giơ tay phát biểu, phát biểu, xung phong
giơ ngón cái ~ đồng ý, khen: like, thả like, bật ngón cái, ngón cái, thumbs up
giơ ngón giữa ~ chửi: ngón giữa, ngón tay thối, middle finger, fuck you
chỉ tay: chỉ trỏ, chỉ vào mặt, chỉ mặt, pointing
khoanh tay ~ chống nạnh: khoanh tay trước ngực
chống nạnh: đứng chống nạnh, tay chống nạnh
nằm: nằm dài, nằm ườn, nằm bẹp, nằm ngửa, nằm sấp, nằm nghiêng, nằm ngang, nằm im, nằm ì, nằm lì, nằm co, nằm khóc, nằm vật vạ, nằm vật ra, nằm lăn ra, nằm một đống, nằm rạp
ngồi: ngồi bệt, ngồi im, ngồi xổm, ngồi thu lu, ngồi bó gối, ngồi co ro, ngồi chồm hổm
đứng hai chân: đứng bằng hai chân, đứng thẳng, đứng như người
trốn ~ bỏ chạy, rình: núp, nấp, ẩn nấp, nép, đứng nép, núp sau tường, nép sau cửa, nép vào góc, trốn trong góc, hide
bế: ẵm, bế ẵm, bồng, xách nách, bị xách nách, nhấc lên
đè ~ bắt nạt: đè đầu, ấn đầu, đè bẹp, đè lên, cưỡi lưng, dìm đầu
bóp cổ ~ đánh: siết cổ, kẹp cổ, khoá cổ, túm cổ
bắn súng ~ doạ nạt: bắn, súng, cầm súng, chĩa súng, xả súng, nổ súng, ngắm bắn, nhắm bắn, vác súng, gun
cầm dao ~ doạ nạt: dao, kề dao, mài dao, giấu dao, ôm dao, vung dao, knife
ngoáy mũi: móc mũi, cạy mũi, ngoáy lỗ mũi
gãi: gãi ngứa, gãi đầu, ngứa, ngứa ngáy
trẻ con: em bé, trẻ em, con nít, bé gái, trẻ con đòi quà, trẻ trâu, baby, nhóc
mèo: con mèo, mèo con, mèo cam, mèo đen, mèo trắng, mèo mặt người, cat, hoàng thượng, sen, boss mèo
chó: con chó, cún, cún con, corgi, shiba, doge, cheems, chihuahua, chó ta, chó vàng, chó đen, chó corgi, chó shiba, gâu gâu, sủa, dog
"""

# Cụm chứa một từ trong bảng nhưng không mang nghĩa của từ đó
IGNORE = """
đánh muỗi, mẹ kiếp, không vui không buồn, đá bóng, bóng đá, đánh răng, chó mèo, hai con chó, mèo tom, tom và jerry, mèo khủng long,
mèo máy xay, mèo ngồi bàn, mèo hoodie, bò ơi, trâu ăn cỏ, giật điện, điện giật, ổ điện, bay, chó mặt người, gấu mèo, đồ tồi tệ, bạn ơi,
nhìn sát, dí sát mặt, nằm trong dự tính, nói xấu, xấu tính, ý đồ xấu, xấu hổ vì bạn, bắn tim, bắn rap, ôm bụng, đi guốc trong bụng, cắn răng chịu đựng, đêm nay, ngồi ngoan, chị ơi, tiếng anh bồi, phim cũ, bản đồ, ngón tay, máy xay sinh tố, địa danh, đi bơi,
thầy hư, tắm sông, để tao xem, ăn thử chưa, ăn cỏ, ăn hành, đi xe buýt, không phải, tóc mái ngố, tính tình, chào hàng,
bồ câu, chú thuật hồi chiến, đàm phán, sư tử, không ăn thua, yêu thương bạo lực, nằm im, lịch sự trước, xay mê, úm ba la, phá cách,
đổi không, căng mắt đọc, nói lái, khua tay múa chân, trời phật ơi, bà hội đồng
"""
